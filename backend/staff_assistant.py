"""Read-only investigation assistant for authorized support staff."""
import json
import os
import re
import time

from backend.database import uid
from support.classify import enabled
import llm

PROMPT_VERSION = 'staff-refund-v1'


def _external_safe(value):
    """Minimize personal data before an optional external model call."""
    if isinstance(value, dict):
        return {key: _external_safe(item) for key, item in value.items()
                if key not in ('name', 'email', 'city', 'customer')}
    if isinstance(value, list):
        return [_external_safe(item) for item in value]
    if isinstance(value, str):
        return re.sub(r'[^\s@]+@[^\s@]+\.[^\s@]+', '[redacted-email]', value)
    return value


def _valid_model_answer(result):
    content = result.get('content') if isinstance(result, dict) else None
    return content.strip() if isinstance(content, str) and 0 < len(content.strip()) <= 4000 else None


def _rows(db, sql, args=()):
    return [dict(row) for row in db.execute(sql, args)]


def _context(db, session):
    refund = None
    if session['refund_request_id']:
        refund = db.execute('''SELECT r.*,d.rule_results,d.decided_by,d.outcome,d.created_at AS checked_at,
            a.external_reference AS reference,a.status AS alert_status,a.created_at AS alert_created_at,o.record,o.policy,c.name,c.email,c.city
            FROM refund_requests r JOIN refund_decisions d ON d.request_id=r.id
            JOIN orders o ON o.id=r.order_id JOIN customers c ON c.id=r.customer_id
            LEFT JOIN refund_alerts a ON a.refund_request_id=r.id WHERE r.id=?''', (session['refund_request_id'],)).fetchone()
    if not refund and session['escalation_id']:
        refund = db.execute('''SELECT r.*,d.rule_results,d.decided_by,d.outcome,d.created_at AS checked_at,
            a.external_reference AS reference,a.status AS alert_status,a.created_at AS alert_created_at,o.record,o.policy,c.name,c.email,c.city
            FROM escalations e JOIN conversations v ON v.id=e.conversation_id
            LEFT JOIN refund_requests r ON r.conversation_id=v.id
            LEFT JOIN refund_decisions d ON d.request_id=r.id JOIN orders o ON o.id=r.order_id
            JOIN customers c ON c.id=o.customer_id LEFT JOIN refund_alerts a ON a.refund_request_id=r.id
            WHERE e.id=? ORDER BY r.created_at DESC LIMIT 1''', (session['escalation_id'],)).fetchone()
    history = _rows(db, '''SELECT role,content,created_at FROM messages WHERE conversation_id=(
        SELECT conversation_id FROM refund_requests WHERE id=? LIMIT 1) ORDER BY seq''', (refund['id'],)) if refund else []
    previous = _rows(db, '''SELECT id,amount,status,reason,created_at FROM refund_requests
        WHERE order_id=? ORDER BY created_at DESC''', (refund['order_id'],)) if refund else []
    return refund, history, previous


def build_report(db, session, question=''):
    refund, history, previous = _context(db, session)
    if not refund:
        case = db.execute('SELECT e.reason,e.status,v.customer_id,v.id AS conversation_id FROM escalations e JOIN conversations v ON v.id=e.conversation_id WHERE e.id=?', (session['escalation_id'],)).fetchone() if session['escalation_id'] else None
        conversation = _rows(db, 'SELECT role,content,created_at FROM messages WHERE conversation_id=? ORDER BY seq', (case['conversation_id'],)) if case else []
        summary = (f"Do not process refund — {case['reason']}." if case
                   else 'Do not process refund — no linked support case.')
        report = {'case_overview': {'status': case['status'] if case else 'unlinked', 'request_id': None},
                  'policy_evaluation': {'conditions': [], 'decision': 'not evaluated', 'decided_by': 'none'},
                  'historical_analysis': {'conversation': conversation, 'previous_refunds': []},
                  'assessment': {'summary': summary, 'missing_information': ['refund request']},
                  'recommended_actions': ['Read the customer conversation and ask for missing order details before making a refund assessment.'],
                  'draft_customer_response': 'A support specialist is reviewing your case. Please share the order number and any relevant details.',
                  'metadata': {'model_name': 'deterministic-policy-context', 'prompt_version': PROMPT_VERSION, 'latency_ms': 0, 'confidence': 1.0, 'uncertainty': ['No refund decision exists'], 'citations': [{'source': 'escalations', 'fields': ['reason', 'status']}, {'source': 'messages', 'fields': ['role', 'content']} ]}}
        return report, summary
    record = json.loads(refund['record'])
    policy = json.loads(refund['policy'])
    rules = json.loads(refund['rule_results'])
    failed = [name.replace('_', ' ') for name, passed in rules.items() if not passed]
    rule_rows = [{'rule': name.replace('_', ' '), 'passed': passed,
                  'explanation': 'Passed' if passed else 'Failed according to the stored policy result'} for name, passed in rules.items()]
    missing = []
    if not record.get('delivered_date'): missing.append('delivery date')
    if not record.get('amount_paid'): missing.append('amount paid')
    if not refund['reason']: missing.append('customer refund reason')
    inconsistencies = []
    if refund['status'] == 'approved' and not refund['alert_status']: inconsistencies.append('Approved request has no refund alert')
    if refund['status'] == 'approved' and not rules.get('no_prior_request', True): inconsistencies.append('Stored approval conflicts with a previous refund request')
    if not failed and not inconsistencies and refund['status'] == 'approved':
        summary = 'Process refund — all policy checks passed.'
    elif failed:
        summary = 'Do not process refund — failed ' + ', '.join(failed) + '.'
    elif inconsistencies or missing:
        summary = 'Do not process refund — check ' + ', '.join(inconsistencies or missing) + '.'
    else:
        summary = 'Do not process refund — awaiting complete review.'
    actions = ['Confirm the stored order and payment records']
    if failed: actions.append('Explain the failed condition to the customer and request clarification if the record may be incomplete')
    if missing or inconsistencies: actions.append('Review the missing or conflicting records before taking an exception action')
    if not failed and not missing and not inconsistencies: actions = ['Review the refund alert and submit it through the authorized payment process.']
    uncertainties = list(missing) + list(inconsistencies)
    citations = [
        {'source': 'refund_requests', 'fields': ['id', 'order_id', 'amount', 'reason', 'status']},
        {'source': 'refund_decisions', 'fields': ['rule_results', 'decided_by', 'outcome', 'created_at']},
        {'source': 'orders', 'fields': ['record.status', 'record.delivered_date', 'amount_paid', 'policy']},
        {'source': 'refund_alerts', 'fields': ['status', 'external_reference']},
        {'source': 'messages', 'fields': ['role', 'content', 'created_at']},
    ]
    report = {'case_overview': {'customer': {'name': refund['name'], 'email': refund['email'], 'city': refund['city']}, 'order_id': refund['order_id'], 'request_id': refund['id'], 'amount': refund['amount'], 'reason': refund['reason'], 'status': refund['status']},
              'policy_evaluation': {'conditions': rule_rows, 'decision': refund['outcome'], 'decided_by': refund['decided_by'], 'checked_at': refund['checked_at']},
              'historical_analysis': {'previous_refunds': previous, 'conversation': history},
              'assessment': {'summary': summary, 'missing_information': missing, 'inconsistencies': inconsistencies, 'order_status': record.get('status'), 'delivery_date': record.get('delivered_date'), 'amount_paid': record.get('amount_paid'), 'policy': policy},
              'recommended_actions': actions,
              'draft_customer_response': ('Your refund request for ' + refund['order_id'] + ' was approved and an alert was created for processing. The support reference is ' + refund['id'] + '.') if refund['status'] == 'approved' else ('We could not approve the refund for ' + refund['order_id'] + ' because ' + ', '.join(failed) + '. A support specialist can review additional information you provide.'),
              'metadata': {'model_name': 'deterministic-policy-context', 'prompt_version': PROMPT_VERSION,
                           'latency_ms': 0, 'confidence': 1.0, 'uncertainty': uncertainties,
                           'citations': citations}}
    answer = summary
    question = question.lower()
    if 'what should' in question or 'check' in question:
        verdict = 'Process refund' if not failed and not inconsistencies and refund['status'] == 'approved' else 'Do not process refund'
        detail = ', '.join(failed or missing or inconsistencies or ['order status and refund alert'])
        answer = f'{verdict} — check {detail}.'
    if 'draft' in question: answer = report['draft_customer_response']
    if 'why' in question and failed: answer = 'Do not process refund — failed ' + ', '.join(failed) + '.'
    if enabled():
        try:
            prompt = {'case_overview': report['case_overview'], 'policy_evaluation': report['policy_evaluation'],
                      'assessment': report['assessment'], 'staff_question': question}
            started = time.perf_counter()
            result = llm.chat([{'role': 'system', 'content': 'Reply in ONE short line only: start with "Process refund —" or "Do not process refund —" followed by a short reason from the supplied facts. Never approve, reject, or execute a refund.'},
                               {'role': 'user', 'content': json.dumps(_external_safe(prompt), ensure_ascii=False)}], tools=None, temperature=0, timeout=15)
            report['metadata']['latency_ms'] = round((time.perf_counter() - started) * 1000)
            content = _valid_model_answer(result)
            if content:
                line = content.splitlines()[0].strip()[:200]
                if 'draft' in question or line.startswith(('Process refund', 'Do not process refund')):
                    answer = line
                    report['metadata']['model_name'] = os.getenv('SUPPORT_LLM_MODEL', 'configured-llm')
                    report['metadata']['confidence'] = 0.7
                    report['metadata']['uncertainty'] = uncertainties + ['Narrative generated by an optional model; verify against cited records.']
        except Exception:
            report['metadata']['uncertainty'] = uncertainties + ['Optional model unavailable; deterministic report used.']
    return report, answer


def create_session(db, staff, body):
    escalation = body.get('escalation_id')
    request = body.get('refund_request_id')
    if escalation:
        row = db.execute('SELECT id FROM escalations WHERE id=?', (escalation,)).fetchone()
        if not row: raise ValueError('Escalation not found')
    if request:
        row = db.execute('SELECT id FROM refund_requests WHERE id=?', (request,)).fetchone()
        if not row: raise ValueError('Refund request not found')
    if not escalation and not request: raise ValueError('Select a case to analyze')
    sid = uid()
    db.execute('INSERT INTO staff_assistant_sessions(id,staff_id,escalation_id,refund_request_id) VALUES(?,?,?,?)', (sid, staff['id'], escalation, request))
    db.execute('INSERT INTO staff_actions(id,staff_id,session_id,escalation_id,action,reason) VALUES(?,?,?,?,?,?)', (uid(), staff['id'], sid, escalation, 'assistant_session_opened', 'Staff requested case analysis'))
    session = db.execute('SELECT * FROM staff_assistant_sessions WHERE id=?', (sid,)).fetchone()
    report, answer = build_report(db, session)
    db.execute('INSERT INTO staff_assistant_messages(session_id,role,content) VALUES(?,?,?)', (sid, 'assistant', answer))
    report_id = uid()
    meta = report.get('metadata', {})
    model_name = meta.get('model_name') or 'deterministic-policy-context'
    db.execute('INSERT INTO refund_investigation_reports(id,session_id,refund_request_id,report,source,model_name,prompt_version,latency_ms,confidence,uncertainty,citations) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
               (report_id, sid, request, json.dumps(report), 'model' if model_name != 'deterministic-policy-context' else 'policy-context', model_name, meta.get('prompt_version') or PROMPT_VERSION, meta.get('latency_ms', 0), meta.get('confidence', 1.0), json.dumps(meta.get('uncertainty', [])), json.dumps(meta.get('citations', []))))
    return dict(id=sid, report=report, answer=answer)


def message_session(db, staff, sid, content):
    session = db.execute('SELECT * FROM staff_assistant_sessions WHERE id=? AND staff_id=?', (sid, staff['id'])).fetchone()
    if not session: raise ValueError('Assistant session not found')
    if not isinstance(content, str) or not content.strip() or len(content) > 4000: raise ValueError('Enter a question up to 4,000 characters')
    db.execute('INSERT INTO staff_assistant_messages(session_id,role,content) VALUES(?,?,?)', (sid, 'staff', content.strip()))
    db.execute('INSERT INTO staff_actions(id,staff_id,session_id,action,reason) VALUES(?,?,?,?,?)', (uid(), staff['id'], sid, 'assistant_question', content.strip()))
    report, answer = build_report(db, session, content)
    db.execute('INSERT INTO staff_assistant_messages(session_id,role,content) VALUES(?,?,?)', (sid, 'assistant', answer))
    report_id = uid()
    meta = report.get('metadata', {})
    model_name = meta.get('model_name') or 'deterministic-policy-context'
    db.execute('INSERT INTO refund_investigation_reports(id,session_id,refund_request_id,report,source,model_name,prompt_version,latency_ms,confidence,uncertainty,citations) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
               (report_id, sid, session['refund_request_id'], json.dumps(report), 'model' if model_name != 'deterministic-policy-context' else 'policy-context', model_name, meta.get('prompt_version') or PROMPT_VERSION, meta.get('latency_ms', 0), meta.get('confidence', 1.0), json.dumps(meta.get('uncertainty', [])), json.dumps(meta.get('citations', []))))
    db.execute('UPDATE staff_assistant_sessions SET updated_at=CURRENT_TIMESTAMP WHERE id=?', (sid,))
    return {'answer': answer, 'report': report}
