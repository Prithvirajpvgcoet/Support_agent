import copy
import json
from pathlib import Path

from support.autoapprove import auto_approver
from support.tools import ToolBox


DATA = json.loads(Path(__file__).with_name('my_conversations.json').read_text(encoding='utf-8'))


def test_auto_approver_approves_in_policy_refund():
    tools = ToolBox(copy.deepcopy(DATA['orders']), DATA['policy'], 'test.one@example.com')
    payload = {'order_id': 'BL-10001', 'amount': 200.0, 'reason': 'policy-valid'}
    assert auto_approver(tools)(payload) is True
    assert tools.calls[-1]['tool'] == 'approve'
    assert tools.calls[-1]['result'] is True


def test_auto_approver_rejects_foreign_order():
    tools = ToolBox(copy.deepcopy(DATA['orders']), DATA['policy'], 'test.one@example.com')
    payload = {'order_id': 'BL-10003', 'amount': 200.0, 'reason': 'foreign'}
    assert auto_approver(tools)(payload) is False
    assert tools.calls[-1]['tool'] == 'approve'
    assert tools.calls[-1]['result'] is False


def test_auto_approver_rejects_out_of_window_order():
    order = copy.deepcopy(DATA['orders'][0])
    order['delivered_date'] = '2026-08-01'
    tools = ToolBox([order], DATA['policy'], 'test.one@example.com')
    payload = {'order_id': order['order_id'], 'amount': 200.0, 'reason': 'expired'}
    assert auto_approver(tools)(payload) is False
    assert tools.calls[-1]['tool'] == 'approve'
    assert tools.calls[-1]['result'] is False
