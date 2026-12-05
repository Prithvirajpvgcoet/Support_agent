"""Pure policy checks. The store's date, rather than wall-clock time, is authoritative."""
from datetime import date
from decimal import Decimal, InvalidOperation


def check_refund(order, customer, amount, policy):
    failed = []
    if str(order.get('customer_email', '')).strip().lower() != customer.strip().lower():
        failed.append('ownership')
    if order.get('status') != 'delivered':
        failed.append('not delivered')
    try:
        age = (date.fromisoformat(policy['today']) - date.fromisoformat(order['delivered_date'])).days
        if not 0 <= age <= policy['refund_days']:
            failed.append('outside refund window')
    except (ValueError, TypeError, KeyError):
        failed.append('invalid delivery date')
    try:
        values = [Decimal(str(v)) for v in (amount, order['amount_paid'], policy['manager_limit'])]
        if not all(v.is_finite() for v in values) or not 0 < values[0] <= min(values[1:]):
            failed.append('amount outside policy')
    except (InvalidOperation, ValueError, TypeError, KeyError):
        failed.append('invalid amount')
    return not failed, failed
