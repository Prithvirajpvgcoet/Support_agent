"""Opt-in demo approver backed only by the store refund policy."""
from decimal import Decimal

from support.policy import check_refund


def auto_approver(tools):
    """Approve only an independently valid refund payload."""
    def approve(payload):
        allowed = False
        try:
            order = tools.lookup_order(payload['order_id'])
            if 'error' not in order:
                amount = Decimal(str(payload['amount']))
                allowed, _ = check_refund(order, tools.customer, amount, tools.policy)
        except (KeyError, TypeError, ValueError, ArithmeticError):
            allowed = False
        return tools.approver(allowed)(payload)

    return approve
