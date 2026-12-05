"""Route table and application-level API dispatch.

This module deliberately knows nothing about HTTP sockets, headers, or static
files.  It receives a database connection and a normalized request instead,
which keeps the application behavior testable without starting a server.
"""

import hashlib
import json
import re
import secrets
import time
from datetime import datetime, timedelta, timezone

from backend.database import credential, matches, uid
from backend.service import assess, owned, refunds, rows, submit
from backend.staff_assistant import create_session, message_session
from backend.refund_alerts import transition_alert

from .auth import require_permission
from .errors import Problem
from .schemas import field, paginate, query_options


ROUTES = {
    'post': ['register', 'login', 'logout', 'conversations', 'conversations/{id}/messages',
             'conversations/{id}/close', 'conversations/{id}/escalate', 'orders/{id}/refunds',
             'staff/{id}/resolve', 'staff/assistant/sessions',
             'staff/assistant/sessions/{id}/messages', 'refund-alerts/{id}/acknowledge',
             'refund-alerts/{id}/submit', 'refund-alerts/{id}/fail', 'refund-alerts/{id}/retry',
             'staff/{id}/assign', 'staff/{id}/request-info', 'staff/{id}/reply', 'notifications/{id}/read',
             'staff/assistant/sessions/{id}/feedback'],
    'get': ['me', 'orders', 'orders/{id}', 'orders/{id}/tracking', 'orders/{id}/eligibility',
            'conversations', 'conversations/{id}', 'refunds', 'refunds/{id}', 'staff',
            'operations', 'staff/assistant/sessions/{id}', 'refund-alerts', 'notifications']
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
        return {key: customer[key] for key in ('id', 'name', 'email', 'role')}
    if not post and path == 'notifications':
        data = rows(db, 'SELECT * FROM notifications WHERE customer_id=? ORDER BY created_at DESC,id DESC', (owner,))
        return paginate(data, options)
    if post and len(parts) == 3 and parts[0] == 'notifications' and parts[2] == 'read':
        if not db.execute('UPDATE notifications SET read_at=CURRENT_TIMESTAMP WHERE id=? AND customer_id=?',
                          (parts[1], owner)).rowcount:
            raise Problem(404, 'Notification not found')
        return {}
    if path == 'orders' and not post:
        data = rows(db, 'SELECT id,status,amount_paid,payment_status FROM orders '
                    'WHERE customer_id=?' + (' AND status=?' if query and query.get('status') else '') +
                    ' ORDER BY id', (owner,) + ((query['status'],) if query and query.get('status') else ()))
        return paginate(data, options)
    if parts[0] == 'orders' and len(parts) >= 2:
        order = owned(db, owner, parts[1])
        if order and not post:
            record = json.loads(order['record'])
            if len(parts) == 2:
                return {key: value for key, value in record.items() if key != 'note'}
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
                        **submit(db, customer, conversation_id, content, engine))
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
        return paginate(data, options)
    if parts[0] == 'conversations' and len(parts) >= 2:
        conversation_id = parts[1]
        conversation = db.execute('SELECT * FROM conversations WHERE id=? AND customer_id=?',
                                  (conversation_id, owner)).fetchone()
        if conversation:
            if len(parts) == 2 and not post:
                return dict(**dict(conversation), messages=rows(
                    db, 'SELECT * FROM messages WHERE conversation_id=? ORDER BY seq',
                    (conversation_id,)))
            if post and parts[2:] == ['close']:
                db.execute("UPDATE conversations SET status='resolved',updated_at=CURRENT_TIMESTAMP "
                           'WHERE id=?', (conversation_id,))
                return {}
            if post and parts[2:] in (['messages'], ['escalate']):
                if conversation['status'] != 'open':
                    raise Problem(409, 'Start a new conversation to continue')
                content = field(body, 'content', 12000) if parts[2] == 'messages' else 'Speak to a human'
                return submit(db, customer, conversation_id, content, engine)
    if parts[0] in ('staff', 'operations'):
        require_permission(db, customer, 'view_staff_queue' if parts[0] == 'staff' else 'view_operations')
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
            return {'alerts_created': db.execute('SELECT count(*) FROM refund_alerts').fetchone()[0],
                    'processed': db.execute("SELECT count(*) FROM refund_alerts "
                                           "WHERE status IN ('completed','legacy_recorded')").fetchone()[0],
                    'escalated': db.execute('SELECT count(*) FROM escalations').fetchone()[0],
                    'sla_breached': db.execute("SELECT count(*) FROM escalations WHERE status='open' AND sla_due_at < CURRENT_TIMESTAMP").fetchone()[0],
                    'auto_resolved': db.execute("SELECT count(*) FROM agent_events "
                                                "WHERE trace NOT LIKE '%handoff%' "
                                                "AND trace NOT LIKE '%confirm_refund%'").fetchone()[0],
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
            where = (' WHERE ' + ' AND '.join(clauses)) if clauses else ''
            if query and query.get('priority'):
                clauses.append('priority=?')
                params.append(query['priority'])
            where = (' WHERE ' + ' AND '.join(clauses)) if clauses else ''
            queue = rows(db, 'SELECT * FROM escalations' + where +
                         ' ORDER BY created_at DESC,id DESC', tuple(params))
            for item in queue:
                item['history'] = rows(db, 'SELECT m.role,m.content,e.intent,e.classifier,e.trace,e.calls '
                                         'FROM messages m LEFT JOIN agent_events e ON m.seq=e.message_id '
                                         'WHERE conversation_id=? ORDER BY seq',
                                       (item['conversation_id'],))
            return paginate(queue, options)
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
            if not db.execute('UPDATE escalations SET assigned_staff=?,assigned_at=CURRENT_TIMESTAMP,priority=?,sla_due_at=? WHERE id=?',
                              (target, priority, due, parts[1])).rowcount:
                raise Problem(404, 'Escalation not found')
            db.execute('INSERT INTO staff_actions(id,staff_id,escalation_id,action,reason) VALUES(?,?,?,?,?)',
                       (uid(), owner, parts[1], 'case_assigned', f'Assigned to {target}; priority {priority}'))
            return dict(db.execute('SELECT * FROM escalations WHERE id=?', (parts[1],)).fetchone())
        if post and len(parts) == 3 and parts[2] in ('request-info', 'reply'):
            permission = 'request_customer_information' if parts[2] == 'request-info' else 'send_customer_response'
            require_permission(db, customer, permission)
            escalation = db.execute('SELECT e.*,v.customer_id FROM escalations e JOIN conversations v ON v.id=e.conversation_id WHERE e.id=?', (parts[1],)).fetchone()
            if not escalation:
                raise Problem(404, 'Escalation not found')
            content = field(body, 'content', 12000)
            subject = 'Support needs more information' if parts[2] == 'request-info' else 'Update from Basket Lane support'
            kind = 'information_request' if parts[2] == 'request-info' else 'staff_response'
            db.execute('INSERT INTO notifications(id,customer_id,conversation_id,kind,subject,content) VALUES(?,?,?,?,?,?)',
                       (uid(), escalation['customer_id'], escalation['conversation_id'], kind, subject, content))
            db.execute('INSERT INTO messages(conversation_id,role,content) VALUES(?,?,?)',
                       (escalation['conversation_id'], 'assistant', content))
            db.execute('INSERT INTO staff_actions(id,staff_id,escalation_id,action,reason) VALUES(?,?,?,?,?)',
                       (uid(), owner, parts[1], kind, content))
            return {'sent': True, 'kind': kind}
        if post and len(parts) == 3 and parts[2] == 'resolve':
            require_permission(db, customer, 'resolve_escalation')
            if db.execute("UPDATE escalations SET status='resolved',assigned_staff=?,"
                          "resolved_at=CURRENT_TIMESTAMP WHERE id=? AND status='open'",
                          (owner, parts[1])).rowcount:
                db.execute("UPDATE conversations SET status='resolved' WHERE id="
                           "(SELECT conversation_id FROM escalations WHERE id=?)", (parts[1],))
                db.execute('INSERT INTO staff_actions(id,staff_id,escalation_id,action,reason) '
                           'VALUES(?,?,?,?,?)',
                           (uid(), owner, parts[1], 'escalation_resolved',
                            'Staff marked the case resolved'))
                return {}
    if parts[0] == 'refund-alerts':
        require_permission(db, customer, 'view_operations')
        if not post and len(parts) == 1:
            data = rows(db, 'SELECT * FROM refund_alerts ORDER BY created_at DESC,id DESC')
            return paginate(data, options)
        if post and len(parts) == 3 and parts[2] in ('acknowledge', 'submit', 'fail', 'retry'):
            target = {'acknowledge': 'acknowledged', 'submit': 'submitted',
                      'fail': 'failed', 'retry': 'created'}[parts[2]]
            if target == 'failed' and not field(body, 'reason', 1000):
                raise Problem(400, 'Invalid reason')
            return transition_alert(db, parts[1], target, owner,
                                    body.get('reason', '') or 'Staff updated alert status',
                                    body.get('external_reference'))
    raise Problem(404, 'Record unavailable')
