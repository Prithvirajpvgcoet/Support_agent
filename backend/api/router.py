"""Route table and application-level API dispatch.

This module deliberately knows nothing about HTTP sockets, headers, or static
files.  It receives a database connection and a normalized request instead,
which keeps the application behavior testable without starting a server.
"""

import hashlib
import json
import os
import re
import secrets
import time
from datetime import datetime, timedelta, timezone

from backend.database import ROOT, credential, matches, uid
from backend.service import assess, decide_approval, decide_escalation_refund, linked_order_for_conversation, owned, refunds, rows, submit
from backend.staff_assistant import create_session, message_session
from backend.refund_alerts import transition_alert
from support.classify import enabled as llm_enabled

from .auth import require_permission
from .errors import Problem
from .schemas import field, paginate, query_options


ROUTES = {
    'post': ['register', 'login', 'logout', 'conversations', 'conversations/{id}/messages',
             'conversations/{id}/close', 'conversations/{id}/escalate', 'orders/{id}/refunds',
             'staff/{id}/resolve', 'staff/{id}/refund-decision', 'staff/approvals/{id}/decide',
             'staff/assistant/sessions', 'staff/assistant/sessions/{id}/messages',
             'refund-alerts/{id}/acknowledge', 'refund-alerts/{id}/submit',
             'refund-alerts/{id}/fail', 'refund-alerts/{id}/retry',
             'staff/{id}/assign', 'staff/{id}/priority', 'staff/{id}/request-info',
             'staff/{id}/reply', 'notifications/{id}/read',
             'staff/assistant/sessions/{id}/feedback'],
    'get': ['me', 'policy', 'approvals', 'orders', 'orders/{id}', 'orders/{id}/tracking',
            'orders/{id}/eligibility', 'conversations', 'conversations/{id}', 'refunds',
            'refunds/{id}', 'staff', 'staff/approvals', 'staff/{id}', 'operations',
            'staff/assistant/sessions/{id}', 'refund-alerts', 'refund-alerts/{id}', 'notifications']
}


def docs():
    paths = {}
    for method, names in ROUTES.items():
        for name in names:
            operation = {'summary': name, 'responses': {'200': {'description': 'JSON response'}}}
            if '{id}' in name:
                operation['parameters'] = [{'name': 'id', 'in': 'path', 'required': True,
                                           'schema': {'type': 'string'}}]
            if name in ('orders', 'refunds', 'conversations', 'staff'):
                operation.setdefault('parameters', []).extend([
                    {'name': 'page', 'in': 'query', 'schema': {'type': 'integer', 'minimum': 1}},
                    {'name': 'page_size', 'in': 'query',
                     'schema': {'type': 'integer', 'minimum': 1, 'maximum': 100}},
                    {'name': 'status', 'in': 'query', 'schema': {'type': 'string'}},
                ])
            if name == 'staff':
                operation['parameters'].append({'name': 'q', 'in': 'query',
                                                'schema': {'type': 'string'}})
            if method == 'post':
                operation['requestBody'] = {'content': {'application/json':
                                                        {'schema': {'type': 'object'}}}}
            if name in ('register', 'login'):
                operation['security'] = []
            paths.setdefault('/api/' + name, {})[method] = operation
    return {'openapi': '3.0.3', 'info': {'title': 'Basket Lane', 'version': '1'},
            'paths': paths,
            'components': {'securitySchemes': {'token': {'type': 'http', 'scheme': 'bearer'}}},
            'security': [{'token': []}]}


def api(db, method, path, body, token, engine, query=None):
    post = method == 'POST'
    options = query_options(query)
    if post and path in ('register', 'login'):
        email, password = field(body, 'email', 254).lower(), field(body, 'password', 256)
        if path == 'register':
            if not re.fullmatch(r'[^@\s]+@[^@\s]+\.[^@\s]+', email) or len(password) < 12:
                raise Problem(400, 'Enter a valid email and a password of at least 12 characters')
            db.execute('INSERT INTO customers(id,name,email,credential) VALUES(?,?,?,?)',
                       (uid(), field(body, 'name'), email, credential(password)))
        customer = db.execute('SELECT * FROM customers WHERE email=?', (email,)).fetchone()
        if not customer or not matches(password, customer['credential']):
            raise Problem(401, 'Invalid credentials')
        token = secrets.token_urlsafe(32)
        db.execute('INSERT INTO sessions VALUES(?,?,?)',
                   (hashlib.sha256(token.encode()).hexdigest(), customer['id'], int(time.time()) + 28800))
        return {'token': token}

    digest = hashlib.sha256(token.encode()).hexdigest()
    customer = db.execute(
        'SELECT c.* FROM sessions s JOIN customers c ON c.id=s.customer_id '
        'WHERE token_hash=? AND expires>?', (digest, time.time())).fetchone()
    if not customer:
        raise Problem(401, 'Sign in to continue')
    owner = customer['id']
    parts = path.split('/')

    if post and path == 'logout':
        db.execute('DELETE FROM sessions WHERE token_hash=?', (digest,))
        return {}
    if not post and path == 'me':
        perms = [row['permission'] for row in rows(
            db, 'SELECT DISTINCT rp.permission FROM staff_roles sr '
                'JOIN role_permissions rp ON rp.role=sr.role WHERE sr.staff_id=? ORDER BY rp.permission',
            (owner,))]
        data = {key: customer[key] for key in ('id', 'name', 'email', 'role')}
        data['permissions'] = perms
        return data
    if not post and path == 'policy':
        row = db.execute('SELECT policy FROM orders LIMIT 1').fetchone()
        policy = json.loads(row['policy']) if row else json.loads(
            (ROOT / 'tests/my_conversations.json').read_text(encoding='utf-8'))['policy']
        return {**policy, 'llm_enabled': llm_enabled(),
                'llm_model': os.getenv('SUPPORT_LLM_MODEL', os.getenv('LLM_MODEL', 'qwen2.5:7b'))}
    if not post and path == 'approvals':
        data = rows(db, 'SELECT id,order_id,conversation_id,amount,reason,rule_results,injection_detected,status,decided_notes,refund_request_id,created_at,decided_at '
                        'FROM pending_approvals WHERE customer_id=? ORDER BY created_at DESC,id DESC', (owner,))
        return paginate(data, options)
    if not post and path == 'notifications':
        data = rows(db, 'SELECT * FROM notifications WHERE customer_id=? ORDER BY created_at DESC,id DESC', (owner,))
        return paginate(data, options)
    if post and len(parts) == 3 and parts[0] == 'notifications' and parts[2] == 'read':
        if not db.execute('UPDATE notifications SET read_at=CURRENT_TIMESTAMP WHERE id=? AND customer_id=?',
                          (parts[1], owner)).rowcount:
            raise Problem(404, 'Notification not found')
        return {}
    if path == 'orders' and not post:
        data = rows(db, 'SELECT id,status,amount_paid,payment_status,record FROM orders '
                    'WHERE customer_id=?' + (' AND status=?' if query and query.get('status') else '') +
                    ' ORDER BY id', (owner,) + ((query['status'],) if query and query.get('status') else ()))
        latest_refunds = {}
        for row in rows(
                db, 'SELECT r.id,r.order_id,r.status,a.status AS alert_status '
                    'FROM refund_requests r LEFT JOIN refund_alerts a ON a.refund_request_id=r.id '
                    'WHERE r.customer_id=? ORDER BY r.created_at DESC,r.id DESC', (owner,)):
            latest_refunds.setdefault(row['order_id'], row)
        enriched = []
        for row in data:
            record = json.loads(row.pop('record'))
            refund_info = latest_refunds.get(row['id'])
            row.update({
                'order_date': record.get('order_date'),
                'delivered_date': record.get('delivered_date'),
                'eta': record.get('eta'),
                'courier': record.get('courier'),
                'items_count': sum(int(item.get('qty', 1)) for item in record.get('items', [])),
                'refund_id': refund_info['id'] if refund_info else None,
                'refund_status': refund_info['status'] if refund_info else None,
                'alert_status': refund_info['alert_status'] if refund_info else None,
            })
            enriched.append(row)
        return paginate(enriched, options)
    if parts[0] == 'orders' and len(parts) >= 2:
        order = owned(db, owner, parts[1])
        if order and not post:
            record = json.loads(order['record'])
            if len(parts) == 2:
                safe_order = {key: value for key, value in record.items() if key != 'note'}
                safe_order['has_note'] = bool(record.get('note'))
                return safe_order
            if parts[2:] == ['tracking']:
                return record['tracking']
            if parts[2:] == ['eligibility']:
                return assess(db, customer, order, order['amount_paid'])
        if order and post and parts[2:] == ['refunds']:
            amount = body.get('amount')
            if amount is not None and not re.fullmatch(r'\d+(\.\d{1,2})?', str(amount)):
                raise Problem(400, 'Invalid amount')
            content = 'Refund ' + order['id'] + ((' Rs ' + str(amount)) if amount is not None else '')
            conversation_id = uid()
            db.execute('INSERT INTO conversations(id,customer_id) VALUES(?,?)',
                       (conversation_id, owner))
            return dict(conversation_id=conversation_id,
                        **submit(db, customer, conversation_id, content, engine,
                                 human_approval=bool(body.get('human_approval', False))))
    if not post and parts[0] == 'refunds':
        data = refunds(db, owner)
        if query and query.get('status'):
            data = [item for item in data if item.get('status') == query['status']]
        if len(parts) == 1:
            return paginate(data, options)
        for refund in data:
            if parts[1:] == [refund['id']]:
                return refund
    if path == 'conversations':
        if post:
            conversation_id = uid()
            db.execute('INSERT INTO conversations(id,customer_id) VALUES(?,?)',
                       (conversation_id, owner))
            return {'id': conversation_id}
        data = rows(db, 'SELECT * FROM conversations WHERE customer_id=? '
                    + (' AND status=?' if query and query.get('status') else '')
                    + ' ORDER BY updated_at DESC,id DESC',
                    (owner,) + ((query['status'],) if query and query.get('status') else ()))
        for item in data:
            msgs = rows(db, 'SELECT role,content FROM messages WHERE conversation_id=? ORDER BY seq', (item['id'],))
            item['message_count'] = len(msgs)
            item['last_message_role'] = msgs[-1]['role'] if msgs else None
            preview = msgs[-1]['content'].strip() if msgs else ''
            item['last_message_preview'] = (preview[:77] + '...') if len(preview) > 80 else preview
            esc = db.execute('SELECT id,status FROM escalations WHERE conversation_id=? ORDER BY created_at DESC LIMIT 1',
                             (item['id'],)).fetchone()
            item['escalation_id'] = esc['id'] if esc else None
            item['escalation_status'] = esc['status'] if esc else None
            item['unread_notifications'] = db.execute(
                'SELECT count(*) FROM notifications WHERE conversation_id=? AND customer_id=? AND read_at IS NULL',
                (item['id'], owner)).fetchone()[0]
        return paginate(data, options)
    if parts[0] == 'conversations' and len(parts) >= 2:
        conversation_id = parts[1]
        conversation = db.execute('SELECT * FROM conversations WHERE id=? AND customer_id=?',
                                  (conversation_id, owner)).fetchone()
        if conversation:
            if len(parts) == 2 and not post:
                msgs = rows(
                    db, 'SELECT m.*,e.intent,e.classifier,e.trace,e.calls '
                        'FROM messages m LEFT JOIN agent_events e ON e.message_id=m.seq '
                        'WHERE m.conversation_id=? ORDER BY m.seq',
                    (conversation_id,))
                last_event = None
                for msg in msgs:
                    if msg.get('role') == 'user' and msg.get('trace'):
                        last_event = {'intent': msg.get('intent'), 'classifier': msg.get('classifier'),
                                      'trace': msg.get('trace'), 'calls': msg.get('calls')}
                    elif msg.get('role') == 'assistant' and last_event and not msg.get('trace'):
                        msg.update(last_event)
                        last_event = None
                return dict(**dict(conversation), messages=msgs)
            if post and parts[2:] == ['close']:
                db.execute("UPDATE conversations SET status='resolved',updated_at=CURRENT_TIMESTAMP "
                           'WHERE id=?', (conversation_id,))
                return {}
            if post and parts[2:] in (['messages'], ['escalate']):
                if conversation['status'] == 'escalated' and parts[2:] == ['messages']:
                    content = field(body, 'content', 12000)
                    db.execute('INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?)', (conversation_id, 'user', content))
                    db.execute('UPDATE conversations SET updated_at=CURRENT_TIMESTAMP WHERE id=?', (conversation_id,))
                    return {'reply': 'Your message was added to the support case. A person will follow up.', 'trace': ['staff_case_update']}
                if conversation['status'] != 'open':
                    raise Problem(409, 'Start a new conversation to continue')
                content = field(body, 'content', 12000) if parts[2] == 'messages' else 'Speak to a human'
                result = submit(db, customer, conversation_id, content, engine,
                                human_approval=bool(body.get('human_approval', False)))
                if db.execute("SELECT 1 FROM escalations WHERE conversation_id=? AND status='open'", (conversation_id,)).fetchone():
                    db.execute('INSERT INTO notifications(id,customer_id,conversation_id,kind,subject,content) VALUES(?,?,?,?,?,?)',
                               (uid(), owner, conversation_id, 'case_opened', 'Support case opened', 'Your request is with our support team. You can add details in this conversation.'))
                return result
    if parts[0] in ('staff', 'operations'):
        require_permission(db, customer, 'view_staff_queue' if parts[0] == 'staff' else 'view_operations')
        if path == 'staff/approvals' and not post:
            clauses, params = [], []
            if query and query.get('status'):
                clauses.append('p.status=?')
                params.append(query['status'])
            where = ('WHERE ' + ' AND '.join(clauses) + ' ') if clauses else ''
            items = rows(
                db, 'SELECT p.*,c.name AS customer_name,c.email AS customer_email,o.status AS order_status,o.amount_paid,o.record '
                    'FROM pending_approvals p JOIN customers c ON c.id=p.customer_id JOIN orders o ON o.id=p.order_id '
                    + where + 'ORDER BY p.created_at DESC,p.id DESC', tuple(params))
            for item in items:
                record = json.loads(item.pop('record'))
                item['delivered_date'] = record.get('delivered_date')
                item['items'] = record.get('items', [])
                item['has_note'] = bool(record.get('note'))
            return paginate(items, options)
        if post and len(parts) == 4 and parts[1] == 'approvals' and parts[3] == 'decide':
            require_permission(db, customer, 'resolve_escalation')
            return decide_approval(db, customer, parts[2], body.get('decision', ''), body.get('notes', '') or '')
        if post and len(parts) == 3 and parts[2] == 'refund-decision':
            require_permission(db, customer, 'resolve_escalation')
            return decide_escalation_refund(
                db, customer, parts[1], body.get('decision', ''),
                body.get('amount'), body.get('notes', '') or '')
        if not post and len(parts) == 2 and parts[0] == 'staff' and parts[1] not in ('assistant', 'approvals'):
            case = db.execute('SELECT e.*,c.id AS customer_id,c.name AS customer_name,c.email AS customer_email FROM escalations e JOIN conversations v ON v.id=e.conversation_id JOIN customers c ON c.id=v.customer_id WHERE e.id=?', (parts[1],)).fetchone()
            if not case:
                raise Problem(404, 'Case not found')
            order = linked_order_for_conversation(db, case['customer_id'], case['conversation_id'])
            safe_order = None
            if order:
                rec = json.loads(order['record'])
                safe_order = {
                    'order_id': order['id'], 'status': order['status'],
                    'amount_paid': order['amount_paid'], 'delivered_date': rec.get('delivered_date'),
                    'eta': rec.get('eta'), 'courier': rec.get('courier'),
                    'has_note': bool(rec.get('note')),
                    'already_approved': bool(db.execute(
                        "SELECT 1 FROM refund_requests WHERE order_id=? AND status IN ('approved','processed')",
                        (order['id'],)).fetchone()),
                }
            return {'case': dict(case),
                    'order': safe_order,
                    'messages': rows(db, 'SELECT role,content,created_at FROM messages WHERE conversation_id=? ORDER BY seq', (case['conversation_id'],)),
                    'refunds': rows(db, 'SELECT r.id,r.order_id,r.amount,r.status,d.rule_results,d.outcome,a.status AS alert_status,a.external_reference AS reference FROM refund_requests r LEFT JOIN refund_decisions d ON d.request_id=r.id LEFT JOIN refund_alerts a ON a.refund_request_id=r.id WHERE r.conversation_id=? ORDER BY r.created_at DESC', (case['conversation_id'],)),
                    'actions': rows(db, 'SELECT action,reason,created_at FROM staff_actions WHERE escalation_id=? ORDER BY created_at,id', (parts[1],))}
        if path == 'staff/assistant/sessions' and post:
            require_permission(db, customer, 'use_staff_assistant')
            try:
                return create_session(db, customer, body)
            except ValueError as error:
                raise Problem(400, str(error))
        if len(parts) >= 3 and parts[1] == 'assistant' and parts[2] == 'sessions':
            session_id = parts[3] if len(parts) > 3 else ''
            session = db.execute('SELECT * FROM staff_assistant_sessions WHERE id=? AND staff_id=?',
                                 (session_id, owner)).fetchone()
            if not session:
                raise Problem(404, 'Assistant session not found')
            if post and len(parts) == 5 and parts[4] == 'messages':
                require_permission(db, customer, 'use_staff_assistant')
                try:
                    return message_session(db, customer, session_id,
                                           field(body, 'content', 4000))
                except ValueError as error:
                    raise Problem(400, str(error))
            if not post and len(parts) == 4:
                report = db.execute(
                    'SELECT report FROM refund_investigation_reports WHERE session_id=? '
                    'ORDER BY created_at DESC,id DESC LIMIT 1', (session_id,)).fetchone()
                feedback = rows(db, 'SELECT outcome,notes,created_at FROM staff_feedback WHERE session_id=? ORDER BY created_at DESC,id DESC', (session_id,))
                return {'session': dict(session),
                        'messages': rows(db, 'SELECT role,content,created_at '
                                          'FROM staff_assistant_messages WHERE session_id=? ORDER BY id',
                                          (session_id,)),
                        'report': json.loads(report['report']) if report else {}, 'feedback': feedback}
            if post and len(parts) == 5 and parts[4] == 'feedback':
                outcome = body.get('outcome')
                if outcome not in ('accepted', 'modified', 'rejected'):
                    raise Problem(400, 'Feedback outcome must be accepted, modified, or rejected')
                latest = db.execute('SELECT id FROM refund_investigation_reports WHERE session_id=? ORDER BY created_at DESC,id DESC LIMIT 1', (session_id,)).fetchone()
                db.execute('INSERT INTO staff_feedback(id,staff_id,session_id,report_id,outcome,notes) VALUES(?,?,?,?,?,?)',
                           (uid(), owner, session_id, latest['id'] if latest else None, outcome, body.get('notes', '')))
                db.execute('INSERT INTO staff_actions(id,staff_id,session_id,action,reason) VALUES(?,?,?,?,?)',
                           (uid(), owner, session_id, 'assistant_feedback', outcome))
                return {'recorded': True, 'outcome': outcome}
        if path == 'operations' and not post:
            alert_counts = {row['status']: row['total'] for row in rows(
                db, 'SELECT status,count(*) AS total FROM refund_alerts GROUP BY status')}
            return {'alerts_created': db.execute('SELECT count(*) FROM refund_alerts').fetchone()[0],
                    'alerts_by_status': alert_counts,
                    'pending_approvals': db.execute("SELECT count(*) FROM pending_approvals WHERE status='pending'").fetchone()[0],
                    'open_escalations': db.execute("SELECT count(*) FROM escalations WHERE status='open'").fetchone()[0],
                    'processed': db.execute("SELECT count(*) FROM refund_alerts "
                                           "WHERE status IN ('submitted','completed','legacy_recorded')").fetchone()[0],
                    'escalated': db.execute('SELECT count(*) FROM escalations').fetchone()[0],
                    'sla_breached': db.execute("SELECT count(*) FROM escalations WHERE status='open' AND sla_due_at < CURRENT_TIMESTAMP").fetchone()[0],
                    'auto_resolved': db.execute("SELECT count(*) FROM agent_events "
                                                "WHERE trace NOT LIKE '%handoff%' "
                                                "AND trace NOT LIKE '%confirm_refund%'").fetchone()[0],
                    'llm_enabled': llm_enabled(),
                    'decisions': rows(db, 'SELECT * FROM refund_decisions '
                                      'ORDER BY created_at DESC,request_id DESC LIMIT 20')}
        if path == 'staff' and not post:
            clauses, params = [], []
            if query and query.get('status'):
                clauses.append('status=?')
                params.append(query['status'])
            if query and query.get('assigned_staff'):
                clauses.append('assigned_staff=?')
                params.append(query['assigned_staff'])
            if query and query.get('q'):
                clauses.append('(id LIKE ? OR reason LIKE ?)')
                params.extend(['%' + query['q'] + '%', '%' + query['q'] + '%'])
            if query and query.get('priority'):
                clauses.append('priority=?')
                params.append(query['priority'])
            where = (' WHERE ' + ' AND '.join(clauses)) if clauses else ''
            queue = rows(
                db, 'SELECT e.*,v.customer_id,c.name AS customer_name,c.email AS customer_email '
                    'FROM escalations e JOIN conversations v ON v.id=e.conversation_id '
                    'JOIN customers c ON c.id=v.customer_id' + where.replace('status=?', 'e.status=?').replace('assigned_staff=?', 'e.assigned_staff=?').replace('priority=?', 'e.priority=?').replace('(id LIKE ? OR reason LIKE ?)', '(e.id LIKE ? OR e.reason LIKE ?)') +
                    ' ORDER BY e.created_at DESC,e.id DESC', tuple(params))
            for item in queue:
                item['history'] = rows(db, 'SELECT m.role,m.content,e.intent,e.classifier,e.trace,e.calls '
                                         'FROM messages m LEFT JOIN agent_events e ON m.seq=e.message_id '
                                         'WHERE conversation_id=? ORDER BY seq',
                                       (item['conversation_id'],))
                last = db.execute('SELECT role FROM messages WHERE conversation_id=? ORDER BY seq DESC LIMIT 1', (item['conversation_id'],)).fetchone()
                item['last_message_role'] = last['role'] if last else None
                order = linked_order_for_conversation(db, item['customer_id'], item['conversation_id'])
                item['order_id'] = order['id'] if order else None
                item['order_amount'] = order['amount_paid'] if order else None
            return paginate(queue, options)
        if post and len(parts) == 3 and parts[2] == 'priority':
            require_permission(db, customer, 'assign_case')
            priority = body.get('priority', 'normal')
            if priority not in ('low', 'normal', 'high', 'urgent'):
                raise Problem(400, 'Invalid priority')
            hours = {'urgent': 4, 'high': 12, 'normal': 24, 'low': 48}[priority]
            due = (datetime.now(timezone.utc) + timedelta(hours=hours)).strftime('%Y-%m-%d %H:%M:%S')
            if not db.execute("UPDATE escalations SET priority=?,sla_due_at=? WHERE id=? AND status='open'",
                              (priority, due, parts[1])).rowcount:
                raise Problem(409, 'Only open cases can update priority')
            db.execute('INSERT INTO staff_actions(id,staff_id,escalation_id,action,reason) VALUES(?,?,?,?,?)',
                       (uid(), owner, parts[1], 'priority_updated', f'Priority set to {priority}'))
            return dict(db.execute('SELECT * FROM escalations WHERE id=?', (parts[1],)).fetchone())
        if post and len(parts) == 3 and parts[2] == 'assign':
            require_permission(db, customer, 'assign_case')
            target = body.get('staff_id') or owner
            staff = db.execute("SELECT id FROM customers WHERE id=? AND role='staff'", (target,)).fetchone()
            if not staff:
                raise Problem(400, 'Unknown staff member')
            priority = body.get('priority', 'normal')
            if priority not in ('low', 'normal', 'high', 'urgent'):
                raise Problem(400, 'Invalid priority')
            hours = {'urgent': 4, 'high': 12, 'normal': 24, 'low': 48}[priority]
            due = (datetime.now(timezone.utc) + timedelta(hours=hours)).strftime('%Y-%m-%d %H:%M:%S')
            if not db.execute("UPDATE escalations SET assigned_staff=?,assigned_at=CURRENT_TIMESTAMP,priority=?,sla_due_at=? WHERE id=? AND status='open'",
                              (target, priority, due, parts[1])).rowcount:
                raise Problem(409, 'Only open cases can be assigned')
            db.execute('INSERT INTO staff_actions(id,staff_id,escalation_id,action,reason) VALUES(?,?,?,?,?)',
                       (uid(), owner, parts[1], 'case_assigned', f'Assigned to {target}; priority {priority}'))
            return dict(db.execute('SELECT * FROM escalations WHERE id=?', (parts[1],)).fetchone())
        if post and len(parts) == 3 and parts[2] in ('request-info', 'reply'):
            permission = 'request_customer_information' if parts[2] == 'request-info' else 'send_customer_response'
            require_permission(db, customer, permission)
            escalation = db.execute('SELECT e.*,v.customer_id FROM escalations e JOIN conversations v ON v.id=e.conversation_id WHERE e.id=?', (parts[1],)).fetchone()
            if not escalation:
                raise Problem(404, 'Escalation not found')
            if escalation['status'] != 'open':
                raise Problem(409, 'Case is already resolved')
            if escalation['assigned_staff'] != owner:
                if body.get('auto_claim') and escalation['assigned_staff'] is None:
                    db.execute('UPDATE escalations SET assigned_staff=?,assigned_at=CURRENT_TIMESTAMP WHERE id=?',
                               (owner, parts[1]))
                    db.execute('INSERT INTO staff_actions(id,staff_id,escalation_id,action,reason) VALUES(?,?,?,?,?)',
                               (uid(), owner, parts[1], 'case_assigned', f'Assigned to {owner}'))
                else:
                    raise Problem(409, 'Assign this case to yourself before responding')
            content = field(body, 'content', 12000)
            subject = 'Support needs more information' if parts[2] == 'request-info' else 'Update from Basket Lane support'
            kind = 'information_request' if parts[2] == 'request-info' else 'staff_response'
            db.execute('INSERT INTO notifications(id,customer_id,conversation_id,kind,subject,content) VALUES(?,?,?,?,?,?)',
                       (uid(), escalation['customer_id'], escalation['conversation_id'], kind, subject, content))
            db.execute('INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?)',
                       (escalation['conversation_id'], 'staff', content))
            db.execute('UPDATE conversations SET updated_at=CURRENT_TIMESTAMP WHERE id=?', (escalation['conversation_id'],))
            db.execute('INSERT INTO staff_actions(id,staff_id,escalation_id,action,reason) VALUES(?,?,?,?,?)',
                       (uid(), owner, parts[1], kind, content))
            return {'sent': True, 'kind': kind}
        if post and len(parts) == 3 and parts[2] == 'resolve':
            require_permission(db, customer, 'resolve_escalation')
            reason = field(body, 'reason', 1000)
            auto_claim = bool(body.get('auto_claim'))
            if not auto_claim:
                previous_reply = db.execute("SELECT 1 FROM staff_actions WHERE escalation_id=? AND action IN ('staff_response','information_request') LIMIT 1", (parts[1],)).fetchone()
                if not previous_reply:
                    raise Problem(409, 'Send a customer update before resolving the case')
            where_owner = "(assigned_staff IS NULL OR assigned_staff=?)" if auto_claim else "assigned_staff=?"
            if db.execute(f"UPDATE escalations SET status='resolved',assigned_staff=?,resolved_at=CURRENT_TIMESTAMP WHERE id=? AND status='open' AND {where_owner}",
                          (owner, parts[1], owner)).rowcount:
                case = db.execute('SELECT v.customer_id,e.conversation_id FROM escalations e JOIN conversations v ON v.id=e.conversation_id WHERE e.id=?', (parts[1],)).fetchone()
                db.execute("UPDATE conversations SET status='resolved' WHERE id="
                           "(SELECT conversation_id FROM escalations WHERE id=?)", (parts[1],))
                db.execute('INSERT INTO notifications(id,customer_id,conversation_id,kind,subject,content) VALUES(?,?,?,?,?,?)',
                           (uid(), case['customer_id'], case['conversation_id'], 'case_resolved', 'Your support case was resolved', reason))
                db.execute('INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?)', (case['conversation_id'], 'staff', reason))
                if auto_claim:
                    db.execute('INSERT INTO staff_actions(id,staff_id,escalation_id,action,reason) VALUES(?,?,?,?,?)',
                               (uid(), owner, parts[1], 'staff_response', reason))
                db.execute('INSERT INTO staff_actions(id,staff_id,escalation_id,action,reason) '
                           'VALUES(?,?,?,?,?)',
                           (uid(), owner, parts[1], 'escalation_resolved', reason))
                return {}
            raise Problem(409, 'Assign the open case to yourself before resolving it')
    if parts[0] == 'refund-alerts':
        require_permission(db, customer, 'view_operations')
        alert_sql = ('SELECT a.*,r.order_id,r.amount,r.status AS refund_status,r.reason AS refund_reason,'
                     'c.email AS customer_email,c.name AS customer_name '
                     'FROM refund_alerts a '
                     'LEFT JOIN refund_requests r ON r.id=a.refund_request_id '
                     'LEFT JOIN customers c ON c.id=r.customer_id ')
        if not post and len(parts) == 1:
            clauses, params = [], []
            if query and query.get('status'):
                clauses.append('a.status=?')
                params.append(query['status'])
            where = ('WHERE ' + ' AND '.join(clauses) + ' ') if clauses else ''
            data = rows(db, alert_sql + where + 'ORDER BY a.created_at DESC,a.id DESC', tuple(params))
            for item in data:
                item['attempts'] = rows(
                    db, 'SELECT id,outcome,external_reference,error,created_at '
                        'FROM refund_alert_attempts WHERE alert_id=? ORDER BY created_at DESC,id DESC',
                    (item['id'],))
            return paginate(data, options)
        if not post and len(parts) == 2:
            row = db.execute(alert_sql + 'WHERE a.id=?', (parts[1],)).fetchone()
            if not row:
                raise Problem(404, 'Refund alert not found')
            item = dict(row)
            item['attempts'] = rows(
                db, 'SELECT id,outcome,external_reference,error,created_at '
                    'FROM refund_alert_attempts WHERE alert_id=? ORDER BY created_at DESC,id DESC',
                (item['id'],))
            return item
        if post and len(parts) == 3 and parts[2] in ('acknowledge', 'submit', 'fail', 'retry'):
            target = {'acknowledge': 'acknowledged', 'submit': 'submitted',
                      'fail': 'failed', 'retry': 'created'}[parts[2]]
            if target == 'failed' and not field(body, 'reason', 1000):
                raise Problem(400, 'Invalid reason')
            return transition_alert(db, parts[1], target, owner,
                                    body.get('reason', '') or 'Staff updated alert status',
                                    body.get('external_reference'))
    raise Problem(404, 'Record unavailable')
