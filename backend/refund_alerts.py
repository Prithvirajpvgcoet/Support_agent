"""Provider-neutral refund alert lifecycle.

This module records operational hand-off only. It never calls a payment API and
cannot claim that money moved. A future payment adapter can consume the same
idempotency key and append provider outcomes here.
"""

from backend.database import uid
from backend.api.errors import Problem

TRANSITIONS = {
    'created': {'acknowledged', 'submitted', 'cancelled'},
    'acknowledged': {'submitted', 'cancelled'},
    'submitted': {'uncertain', 'failed'},
    'uncertain': {'submitted', 'failed'},
    'failed': {'created', 'cancelled'},
    'cancelled': set(),
    'legacy_recorded': set(),
}


def create_alert(db, request_id, note):
    """Create one alert per refund request, safely across retries."""
    existing = db.execute('SELECT * FROM refund_alerts WHERE refund_request_id=?',
                          (request_id,)).fetchone()
    if existing:
        return dict(existing)
    alert_id = 'AL-' + uid()
    key = 'refund-alert:' + request_id
    db.execute('INSERT INTO refund_alerts(id,refund_request_id,alert_type,status,idempotency_key,notes) '
               'VALUES(?,?,?,?,?,?)',
               (alert_id, request_id, 'refund_approved', 'created', key, note))
    return dict(db.execute('SELECT * FROM refund_alerts WHERE id=?', (alert_id,)).fetchone())


def transition_alert(db, alert_id, target, staff_id, notes='', external_reference=None):
    alert = db.execute('SELECT * FROM refund_alerts WHERE id=?', (alert_id,)).fetchone()
    if not alert:
        raise Problem(404, 'Refund alert not found')
    if target not in TRANSITIONS.get(alert['status'], set()):
        raise Problem(409, f"Cannot change refund alert from {alert['status']} to {target}",
                      code='invalid_alert_transition')
    fields = ['status=?', 'acknowledged_by=?', 'notes=?']
    values = [target, staff_id, notes or alert['notes']]
    if target == 'acknowledged':
        fields.append('acknowledged_at=CURRENT_TIMESTAMP')
    if target == 'submitted':
        fields.extend(['submitted_at=CURRENT_TIMESTAMP', 'attempt_count=attempt_count+1'])
    if target in ('failed', 'uncertain'):
        fields.append('last_error=?')
        values.append(notes or target)
    if external_reference:
        fields.append('external_reference=?')
        values.append(external_reference)
    values.append(alert_id)
    db.execute('UPDATE refund_alerts SET ' + ','.join(fields) + ' WHERE id=?', tuple(values))
    db.execute('INSERT INTO refund_alert_attempts(id,alert_id,idempotency_key,outcome,external_reference,error) '
               'VALUES(?,?,?,?,?,?)',
               (uid(), alert_id, alert['idempotency_key'], target, external_reference,
                notes if target in ('failed', 'uncertain') else None))
    return dict(db.execute('SELECT * FROM refund_alerts WHERE id=?', (alert_id,)).fetchone())

