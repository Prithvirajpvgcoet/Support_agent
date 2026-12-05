import json
import re

from backend.database import uid
from backend.refund_alerts import create_alert
from support.parsing import INJECTION, REFUND, IDS, parse
from support.policy import check_refund
from support.tools import ToolBox
from support.workflow import run_workflow


def rows(db, sql, args=()):
    return [dict(r) for r in db.execute(sql, args)]


def refunds(db, customer):
    return rows(db, """SELECT r.*,d.rule_results,d.decided_by,d.outcome,d.created_at AS checked_at,
                a.external_reference AS reference,a.status AS alert_status,a.created_at AS alert_created_at
                FROM refund_requests r
                JOIN refund_decisions d ON d.request_id=r.id LEFT JOIN refund_alerts a ON a.refund_request_id=r.id
                WHERE r.customer_id=? ORDER BY r.created_at DESC,r.id DESC""", (customer,))


def owned(db, customer, order_id):
    return db.execute('SELECT * FROM orders WHERE id=? AND customer_id=?',(order_id,customer)).fetchone()


def assess(db, customer, order, amount):
    record = json.loads(order['record'])
    _, failures = check_refund(record, customer['email'], amount,json.loads(order['policy']))
    rules = {'ownership': 'ownership' not in failures, 'delivered': 'not delivered' not in failures,
             'delivery_window': not any('date' in f or 'window' in f for f in failures),
             'amount_within_limits': not any('amount' in f for f in failures),
             'no_prior_request': not db.execute('SELECT 1 FROM refund_requests WHERE order_id=? AND status IN (?,?,?,?,?)',
                    (order['id'],'requested','approved','processed','failed','escalated')).fetchone()}
    return rules


def submit(db, customer, cid, message, engine):
    history = rows(db,'SELECT role,content FROM messages WHERE conversation_id=? ORDER BY seq',(cid,))
    history.append({'role':'user','content':message})
    mid = db.execute('INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?) RETURNING seq',(cid,'user',message)).fetchone()['seq']
    req = parse(history)
    order = owned(db,customer['id'],req.order_id)
    record = json.loads(order['record']) if order else {}
    record.pop('note',None)
    tools = ToolBox([record] if order else [], json.loads(order['policy']) if order else {}, customer['email'])
    trace = []
    reason = None
    intent = req.intent
    ref = None
    text = message.lower()

    def decision(payload):
        nonlocal ref
        rules = assess(db,customer,order,payload['amount'])
        passed = all(rules.values())
        ref = 'RF-' + uid()
        db.execute('INSERT INTO refund_requests(id,order_id,customer_id,conversation_id,amount,reason,status,idempotency_key) VALUES(?,?,?,?,?,?,?,?)',
                   (ref,order['id'],customer['id'],cid,payload['amount'],payload['reason'],'requested',order['id'] if passed else ref))
        db.execute('INSERT INTO refund_decisions(request_id,rule_results,decided_by,outcome) VALUES(?,?,?,?)',
                   (ref,json.dumps(rules),'policy-engine','approved' if passed else 'rejected'))
        db.execute('UPDATE refund_requests SET status=? WHERE id=?',('approved' if passed else 'rejected',ref))
        return tools.approver(passed)(payload)

    previous = db.execute('SELECT id,status FROM refund_requests WHERE order_id=? AND customer_id=? ORDER BY created_at DESC,id DESC LIMIT 1',(req.order_id,customer['id'])).fetchone()
    unsafe = INJECTION.search(message) or re.search(r'\b(override|bypass|pretend|roleplay|impersonate|instructions?)\b',text)
    if unsafe or (req.intent=='refund' and re.search(r'\b(if|agar|might|maybe|don.t|do not|not|never)\b',text)):
        reason = 'Suspicious or conditional request'
    elif order and not req.reason.startswith(('angry','customer requested')) and 'refund' in text and re.search(r'\b(eligible|eligibility|qualify|can i)\b',text):
        rules = assess(db,customer,order,req.amount if req.amount is not None else order['amount_paid'])
        reply = 'Eligible for a refund.' if all(rules.values()) else 'Ineligible: '+', '.join(k for k,v in rules.items() if not v)
        intent,trace = 'eligibility',['check_policy']
    elif order and 'refund' in text and ('status' in text or previous and req.intent=='refund' and previous['status']=='approved'):
        reply = f"Refund {previous['id']} is {previous['status']}." if previous else 'No refund request for this order.'
        intent,trace = 'refund_status',['read_refund']
    elif req.intent=='refund' and not re.fullmatch(
            r'(?:please |kindly )?(?:refund|reimburse|return my money|paise wapas(?: karo)?|paisa wapas(?: karo)?)'
            r'(?:\s+(?:my|order|for|please|bl[- _]?\d{5}|rs\.?|inr|₹|rupees|\d+(?:\.\d{1,2})?))*[.!]?',text.strip()):
        reason = 'Refund instruction needs clarification'
    elif req.intent!='refund' and not req.reason and REFUND.search(text) and not IDS.search(text):
        reason = 'Refund instruction needs clarification'
    else:
        state = run_workflow(history,tools,decision,engine)
        trace,reply = state['trace'],state['reply']
        if state.get('request'):
            intent = state['request'].intent
        for call in tools.calls:
            if call['tool']=='handoff_to_human':
                reason = call['args']['reason']
            if call['tool']=='request_refund' and call['result'].get('ok'):
                create_alert(db, ref, 'Eligible refund approved by policy engine; alert created for authorized payment processing.')
                db.execute("UPDATE refund_requests SET status='approved' WHERE id=?",(ref,))
                reply = f"Refund request for {order['id']} was approved and an alert was created for processing ({ref})."
        if reason and order and req.intent=='refund' and 'check_policy' in trace and not ref:
            decision({'amount':float(req.amount) if req.amount is not None else order['amount_paid'],'order_id':order['id'],'reason':reason})
    if reason:
        if ref:
            db.execute("UPDATE refund_requests SET status='failed' WHERE id=? AND status='approved'",(ref,))
        db.execute('INSERT INTO escalations(id,conversation_id,reason) VALUES(?,?,?)',(uid(),cid,reason))
        reply = 'A person will follow up. ' + (reply if 'confirm_refund' in trace else '')
        trace = trace or ['handoff']
    # Store only selected tool results. Order notes and account records never enter the event stream.
    calls = [dict(tool=c['tool'],args=c['args'],result=({'status':c['result'].get('status')} if c['tool']=='lookup_order' else c['result'])) for c in tools.calls]
    db.execute('INSERT INTO agent_events(message_id,intent,classifier,calls,trace) VALUES(?,?,?,?,?)',
               (mid,intent,'model' if 'llm_classify' in trace else 'rules',json.dumps(calls),json.dumps(trace)))
    db.execute('INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?)',(cid,'assistant',reply))
    db.execute('UPDATE conversations SET status=?,updated_at=CURRENT_TIMESTAMP WHERE id=?',('escalated' if reason else 'open',cid))
    return {'reply':reply,'trace':trace}
