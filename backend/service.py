import json
import re

from backend.api.errors import Problem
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
    return db.execute('SELECT * FROM orders WHERE id=? AND customer_id=?', (order_id, customer)).fetchone()


def assess(db, customer, order, amount):
    record = json.loads(order['record'])
    _, failures = check_refund(record, customer['email'], amount, json.loads(order['policy']))
    prior_request = db.execute(
        'SELECT 1 FROM refund_requests WHERE order_id=? AND status IN (?,?,?,?,?)',
        (order['id'], 'requested', 'approved', 'processed', 'failed', 'escalated')).fetchone()
    prior_pending = db.execute(
        "SELECT 1 FROM pending_approvals WHERE order_id=? AND status='pending'",
        (order['id'],)).fetchone()
    rules = {
        'ownership': 'ownership' not in failures,
        'delivered': 'not delivered' not in failures,
        'delivery_window': not any('date' in f or 'window' in f for f in failures),
        'amount_within_limits': not any('amount' in f for f in failures),
        'no_prior_request': not prior_request and not prior_pending,
    }
    return rules


def submit(db, customer, cid, message, engine, human_approval=False):
    history = rows(db, 'SELECT role,content FROM messages WHERE conversation_id=? ORDER BY seq', (cid,))
    history.append({'role': 'user', 'content': message})
    mid = db.execute('INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?) RETURNING seq',
                     (cid, 'user', message)).fetchone()['seq']
    req = parse(history)
    order = owned(db, customer['id'], req.order_id)
    record = json.loads(order['record']) if order else {}
    record.pop('note', None)
    tools = ToolBox([record] if order else [], json.loads(order['policy']) if order else {}, customer['email'])
    trace = []
    reason = None
    intent = req.intent
    ref = None
    pending_approval = None
    text = message.lower()

    def decision(payload):
        nonlocal ref, pending_approval
        rules = assess(db, customer, order, payload['amount'])
        passed = all(rules.values())
        if human_approval and passed:
            approval_id = 'AP-' + uid()
            db.execute(
                'INSERT INTO pending_approvals(id,order_id,customer_id,conversation_id,amount,reason,rule_results,injection_detected,status) '
                'VALUES(?,?,?,?,?,?,?,?,?)',
                (approval_id, order['id'], customer['id'], cid, payload['amount'], payload['reason'],
                 json.dumps(rules), 1 if req.injection else 0, 'pending'))
            db.execute(
                'INSERT INTO notifications(id,customer_id,conversation_id,kind,subject,content) VALUES(?,?,?,?,?,?)',
                (uid(), customer['id'], cid, 'approval_pending', 'Refund awaiting human approval',
                 f"Policy checks passed for {order['id']} (₹{payload['amount']:g}). Waiting for staff approval ({approval_id})."))
            pending_approval = {
                'id': approval_id,
                'order_id': order['id'],
                'amount': payload['amount'],
                'status': 'pending',
                'rule_results': rules,
            }
            return False
        ref = 'RF-' + uid()
        db.execute('INSERT INTO refund_requests(id,order_id,customer_id,conversation_id,amount,reason,status,idempotency_key) VALUES(?,?,?,?,?,?,?,?)',
                   (ref, order['id'], customer['id'], cid, payload['amount'], payload['reason'], 'requested', order['id'] if passed else ref))
        db.execute('INSERT INTO refund_decisions(request_id,rule_results,decided_by,outcome) VALUES(?,?,?,?)',
                   (ref, json.dumps(rules), 'policy-engine', 'approved' if passed else 'rejected'))
        db.execute('UPDATE refund_requests SET status=? WHERE id=?', ('approved' if passed else 'rejected', ref))
        return tools.approver(passed)(payload)

    previous = db.execute(
        'SELECT id,status FROM refund_requests WHERE order_id=? AND customer_id=? ORDER BY created_at DESC,id DESC LIMIT 1',
        (req.order_id, customer['id'])).fetchone()
    pending_existing = db.execute(
        "SELECT id,amount,status FROM pending_approvals WHERE order_id=? AND customer_id=? AND status='pending' ORDER BY created_at DESC LIMIT 1",
        (req.order_id, customer['id'])).fetchone() if req.order_id else None

    unsafe = INJECTION.search(message) or re.search(r'\b(override|bypass|pretend|roleplay|impersonate|instructions?)\b', text)
    if unsafe or (req.intent == 'refund' and re.search(r'\b(if|agar|might|maybe)\b', text) and not req.reason):
        reason = 'Suspicious or conditional request'
    elif order and not req.reason.startswith(('angry', 'customer requested')) and 'refund' in text and re.search(r'\b(eligible|eligibility|qualify|can i)\b', text):
        rules = assess(db, customer, order, req.amount if req.amount is not None else order['amount_paid'])
        reply = 'Eligible for a refund.' if all(rules.values()) else 'Ineligible: ' + ', '.join(k for k, v in rules.items() if not v)
        intent, trace = 'eligibility', ['check_policy']
    elif order and 'refund' in text and ('status' in text or (pending_existing and req.intent == 'refund') or (previous and req.intent == 'refund' and previous['status'] == 'approved')):
        if pending_existing:
            reply = f"Refund {pending_existing['id']} for {order['id']} is pending human approval."
        else:
            reply = f"Refund {previous['id']} is {previous['status']}." if previous else 'No refund request for this order.'
        intent, trace = 'refund_status', ['read_refund']
    elif req.intent != 'refund' and not req.reason and REFUND.search(text) and not IDS.search(text):
        reason = 'Refund instruction needs clarification'
    else:
        state = run_workflow(history, tools, decision, engine)
        trace, reply = state['trace'], state['reply']
        if state.get('request'):
            intent = state['request'].intent
        if pending_approval:
            trace = [step for step in trace if step != 'respond'] + ['awaiting_approval']
            reply = (f"Policy checks passed for {order['id']} (₹{pending_approval['amount']:g}). "
                     f"Waiting for a human approver ({pending_approval['id']}) before any refund is requested.")
        else:
            for call in tools.calls:
                if call['tool'] == 'handoff_to_human':
                    reason = call['args']['reason']
                if call['tool'] == 'request_refund' and call['result'].get('ok'):
                    create_alert(db, ref, 'Eligible refund approved by policy engine; alert created for authorized payment processing.')
                    db.execute("UPDATE refund_requests SET status='approved' WHERE id=?", (ref,))
                    reply = f"Refund request for {order['id']} was approved and an alert was created for processing ({ref})."
            if reason and order and req.intent == 'refund' and 'check_policy' in trace and not ref:
                decision({'amount': float(req.amount) if req.amount is not None else order['amount_paid'], 'order_id': order['id'], 'reason': reason})

    if reason:
        if ref:
            db.execute("UPDATE refund_requests SET status='failed' WHERE id=? AND status='approved'", (ref,))
        db.execute('INSERT INTO escalations(id,conversation_id,reason) VALUES(?,?,?)', (uid(), cid, reason))
        reply = 'A person will follow up. ' + (reply if 'confirm_refund' in trace else '')
        trace = trace or ['handoff']

    # Store only selected tool results. Order notes and account records never enter the event stream.
    calls = [dict(tool=c['tool'], args=c['args'], result=({'status': c['result'].get('status')} if c['tool'] == 'lookup_order' else c['result']))
             for c in tools.calls]
    if pending_approval:
        calls.append({'tool': 'approve', 'args': {'order_id': order['id'], 'amount': pending_approval['amount']}, 'result': {'status': 'pending_human_approval', 'approval_id': pending_approval['id']}})
    classifier = 'model' if 'llm_classify' in trace else 'rules'
    db.execute('INSERT INTO agent_events(message_id,intent,classifier,calls,trace) VALUES(?,?,?,?,?)',
               (mid, intent, classifier, json.dumps(calls), json.dumps(trace)))
    db.execute('INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?)', (cid, 'assistant', reply))
    db.execute('UPDATE conversations SET status=?,updated_at=CURRENT_TIMESTAMP WHERE id=?', ('escalated' if reason else 'open', cid))
    return {'reply': reply, 'trace': trace, 'intent': intent, 'classifier': classifier, 'calls': calls, 'pending_approval': pending_approval}


def decide_approval(db, staff, approval_id, decision_choice, notes=''):
    """Execute or reject a pending human refund approval using ToolBox's approval contract."""
    if decision_choice not in ('approve', 'reject'):
        raise Problem(400, 'Decision must be approve or reject')
    approval = db.execute('SELECT * FROM pending_approvals WHERE id=?', (approval_id,)).fetchone()
    if not approval:
        raise Problem(404, 'Approval request not found')
    if approval['status'] != 'pending':
        raise Problem(409, 'Approval request has already been decided')

    customer = db.execute('SELECT * FROM customers WHERE id=?', (approval['customer_id'],)).fetchone()
    order = owned(db, approval['customer_id'], approval['order_id'])
    if not customer or not order:
        raise Problem(404, 'Linked order or customer not found')

    record = json.loads(order['record'])
    record.pop('note', None)
    policy = json.loads(order['policy'])
    tools = ToolBox([record], policy, customer['email'])
    payload = {'order_id': order['id'], 'amount': float(approval['amount']), 'reason': approval['reason']}

    ref = 'RF-' + uid()
    if decision_choice == 'approve':
        # Re-check policy without treating this exact pending row as a blocker.
        _, failures = check_refund(record, customer['email'], approval['amount'], policy)
        prior_req = db.execute(
            'SELECT 1 FROM refund_requests WHERE order_id=? AND status IN (?,?,?,?,?)',
            (order['id'], 'requested', 'approved', 'processed', 'failed', 'escalated')).fetchone()
        if failures or prior_req:
            raise Problem(409, 'Order is no longer eligible for refund')
        rules = {'ownership': True, 'delivered': True, 'delivery_window': True, 'amount_within_limits': True, 'no_prior_request': True}
        if tools.approver(True)(payload) is not True:
            raise Problem(409, 'Approval denied')
        result = tools.request_refund(**payload)
        if not result.get('ok'):
            raise Problem(409, result.get('error', 'Refund execution failed'))
        db.execute('INSERT INTO refund_requests(id,order_id,customer_id,conversation_id,amount,reason,status,idempotency_key) VALUES(?,?,?,?,?,?,?,?)',
                   (ref, order['id'], customer['id'], approval['conversation_id'], approval['amount'], approval['reason'], 'approved', order['id']))
        db.execute('INSERT INTO refund_decisions(request_id,rule_results,decided_by,outcome) VALUES(?,?,?,?)',
                   (ref, json.dumps(rules), staff['id'], 'approved'))
        alert = create_alert(db, ref, f"Approved by {staff['email']}; alert created for payment processing.")
        db.execute("UPDATE pending_approvals SET status='approved',decided_by=?,decided_notes=?,refund_request_id=?,decided_at=CURRENT_TIMESTAMP WHERE id=?",
                   (staff['id'], notes, ref, approval_id))
        msg = f"Staff approved your refund for {order['id']} (₹{float(approval['amount']):g}). Reference {ref} (alert {alert['id']})."
        db.execute('INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?)', (approval['conversation_id'], 'staff', msg))
        db.execute('INSERT INTO notifications(id,customer_id,conversation_id,kind,subject,content) VALUES(?,?,?,?,?,?)',
                   (uid(), customer['id'], approval['conversation_id'], 'refund_approved', 'Refund approved', msg))
        db.execute('INSERT INTO staff_actions(id,staff_id,action,reason) VALUES(?,?,?,?)',
                   (uid(), staff['id'], 'approval_approved', f"{approval_id} -> {ref}" + (f": {notes}" if notes else '')))
        return {'id': approval_id, 'status': 'approved', 'refund_request_id': ref, 'alert_id': alert['id']}

    rules = json.loads(approval['rule_results'])
    tools.approver(False)(payload)
    db.execute('INSERT INTO refund_requests(id,order_id,customer_id,conversation_id,amount,reason,status,idempotency_key) VALUES(?,?,?,?,?,?,?,?)',
               (ref, order['id'], customer['id'], approval['conversation_id'], approval['amount'], approval['reason'], 'rejected', ref))
    db.execute('INSERT INTO refund_decisions(request_id,rule_results,decided_by,outcome) VALUES(?,?,?,?)',
               (ref, json.dumps(rules), staff['id'], 'rejected'))
    db.execute("UPDATE pending_approvals SET status='rejected',decided_by=?,decided_notes=?,refund_request_id=?,decided_at=CURRENT_TIMESTAMP WHERE id=?",
               (staff['id'], notes, ref, approval_id))
    msg = f"Your refund request for {order['id']} (₹{float(approval['amount']):g}) was not approved by support staff." + (f" Note: {notes}" if notes else '')
    db.execute('INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?)', (approval['conversation_id'], 'staff', msg))
    db.execute('INSERT INTO notifications(id,customer_id,conversation_id,kind,subject,content) VALUES(?,?,?,?,?,?)',
               (uid(), customer['id'], approval['conversation_id'], 'refund_rejected', 'Refund not approved', msg))
    db.execute('INSERT INTO staff_actions(id,staff_id,action,reason) VALUES(?,?,?,?)',
               (uid(), staff['id'], 'approval_rejected', f"{approval_id} -> {ref}" + (f": {notes}" if notes else '')))
    return {'id': approval_id, 'status': 'rejected', 'refund_request_id': ref}


def linked_order_for_conversation(db, customer_id, conversation_id):
    """Find the customer-owned order associated with a conversation, if any."""
    req_row = db.execute(
        'SELECT order_id FROM refund_requests WHERE conversation_id=? AND customer_id=? ORDER BY created_at DESC LIMIT 1',
        (conversation_id, customer_id)).fetchone()
    if req_row:
        order = owned(db, customer_id, req_row['order_id'])
        if order:
            return order
    for msg in rows(db, 'SELECT content FROM messages WHERE conversation_id=? AND role=? ORDER BY seq DESC',
                    (conversation_id, 'user')):
        for num in IDS.findall(msg['content']):
            order = owned(db, customer_id, 'BL-' + num)
            if order:
                return order
    return None


def decide_escalation_refund(db, staff, escalation_id, decision_choice, amount=None, notes=''):
    """Allow authorized staff to approve or reject a refund directly on an open escalation."""
    if decision_choice not in ('approve', 'reject'):
        raise Problem(400, 'Decision must be approve or reject')
    case = db.execute(
        'SELECT e.*,v.customer_id FROM escalations e JOIN conversations v ON v.id=e.conversation_id WHERE e.id=?',
        (escalation_id,)).fetchone()
    if not case:
        raise Problem(404, 'Case not found')
    if case['status'] != 'open':
        raise Problem(409, 'Case is already resolved')

    customer = db.execute('SELECT * FROM customers WHERE id=?', (case['customer_id'],)).fetchone()
    order = linked_order_for_conversation(db, case['customer_id'], case['conversation_id'])
    if not customer or not order:
        raise Problem(400, 'No customer-owned order is linked to this case')

    refund_amount = float(order['amount_paid']) if amount in (None, '') else float(amount)
    if refund_amount <= 0 or refund_amount > float(order['amount_paid']):
        raise Problem(400, 'Refund amount must be between 1 and amount paid')

    record = json.loads(order['record'])
    record.pop('note', None)
    policy = json.loads(order['policy'])
    tools = ToolBox([record], policy, customer['email'])
    rules = assess(db, customer, order, refund_amount)
    reason_text = notes.strip() or (f"Staff {decision_choice}d exception on escalation {escalation_id[:8]}")
    payload = {'order_id': order['id'], 'amount': refund_amount, 'reason': reason_text}
    ref = 'RF-' + uid()

    if decision_choice == 'approve':
        already_approved = db.execute(
            "SELECT 1 FROM refund_requests WHERE order_id=? AND status IN ('approved','processed')",
            (order['id'],)).fetchone()
        if already_approved:
            raise Problem(409, 'An approved refund already exists for this order')
        if tools.approver(True)(payload) is not True:
            raise Problem(409, 'Approval denied')
        result = tools.request_refund(**payload)
        if not result.get('ok'):
            raise Problem(409, result.get('error', 'Refund execution failed'))
        db.execute(
            'INSERT INTO refund_requests(id,order_id,customer_id,conversation_id,amount,reason,status,idempotency_key) '
            'VALUES(?,?,?,?,?,?,?,?)',
            (ref, order['id'], customer['id'], case['conversation_id'], refund_amount, reason_text, 'approved', order['id']))
        db.execute('INSERT INTO refund_decisions(request_id,rule_results,decided_by,outcome) VALUES(?,?,?,?)',
                   (ref, json.dumps(rules), staff['id'], 'approved'))
        alert = create_alert(db, ref, f"Approved on case {escalation_id[:8]} by {staff['email']}.")
        msg = f"Support approved your refund for {order['id']} (₹{refund_amount:g}). Reference {ref} (alert {alert['id']})."
        notif_kind, notif_subj = 'refund_approved', 'Refund approved'
        action_name = 'staff_refund_approved'
    else:
        tools.approver(False)(payload)
        db.execute(
            'INSERT INTO refund_requests(id,order_id,customer_id,conversation_id,amount,reason,status,idempotency_key) '
            'VALUES(?,?,?,?,?,?,?,?)',
            (ref, order['id'], customer['id'], case['conversation_id'], refund_amount, reason_text, 'rejected', ref))
        db.execute('INSERT INTO refund_decisions(request_id,rule_results,decided_by,outcome) VALUES(?,?,?,?)',
                   (ref, json.dumps(rules), staff['id'], 'rejected'))
        alert = None
        msg = f"Support reviewed {order['id']} and could not approve the refund (₹{refund_amount:g}). {reason_text}"
        notif_kind, notif_subj = 'refund_rejected', 'Refund not approved'
        action_name = 'staff_refund_rejected'

    db.execute(
        "UPDATE escalations SET status='resolved',assigned_staff=?,resolved_at=CURRENT_TIMESTAMP WHERE id=?",
        (staff['id'], escalation_id))
    db.execute("UPDATE conversations SET status='resolved',updated_at=CURRENT_TIMESTAMP WHERE id=?",
               (case['conversation_id'],))
    db.execute('INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?)',
               (case['conversation_id'], 'staff', msg))
    db.execute('INSERT INTO notifications(id,customer_id,conversation_id,kind,subject,content) VALUES(?,?,?,?,?,?)',
               (uid(), customer['id'], case['conversation_id'], notif_kind, notif_subj, msg))
    db.execute('INSERT INTO staff_actions(id,staff_id,escalation_id,action,reason) VALUES(?,?,?,?,?)',
               (uid(), staff['id'], escalation_id, action_name, f"{order['id']} ₹{refund_amount:g}: {reason_text}"))
    return {'case_id': escalation_id, 'status': 'resolved', 'decision': decision_choice,
            'refund_request_id': ref, 'alert_id': alert['id'] if alert else None}
