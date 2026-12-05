from datetime import date, timedelta
from decimal import Decimal

import pytest

from support.policy import check_refund


@pytest.mark.parametrize('days,amount,status,expected', [
    (10, '500', 'delivered', True), (11, '500', 'delivered', False),
    (-1, '500', 'delivered', False), (0, '500', 'delivered', True),
    (1, '0', 'delivered', False), (1, '-1', 'delivered', False),
    (1, '2000', 'delivered', True), (1, '2000.01', 'delivered', False),
    (1, '3001', 'delivered', False), (1, 'NaN', 'delivered', False),
    (1, 'Infinity', 'delivered', False), (1, '500', 'cancelled', False),
    (1, '500', 'placed', False), (1, '500', 'out_for_delivery', False),
])
def test_boundaries(days, amount, status, expected):
    today = date(2026, 9, 20)
    policy = {'today': today.isoformat(), 'refund_days': 10, 'manager_limit': 2000}
    order = {'customer_email': 'owner@example.com', 'status': status, 'amount_paid': 3000,
             'delivered_date': (today - timedelta(days=days)).isoformat()}
    assert check_refund(order, 'owner@example.com', Decimal(amount), policy)[0] is expected
