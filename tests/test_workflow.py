import json
from pathlib import Path

import pytest

import llm
from support.tools import ToolBox
from support.workflow import run_workflow

DATA = json.loads(Path(__file__).with_name('my_conversations.json').read_text(encoding='utf-8'))


@pytest.fixture(params=['native', 'langgraph'])
def engine(request):
    if request.param == 'langgraph':
        pytest.importorskip('langgraph.graph', reason='Install requirements-langgraph.txt for real graph tests')
    return request.param


@pytest.mark.parametrize('text,answer,expected', [
    ('Track BL-10002', True, ['parse_rules', 'resolve_order', 'track', 'respond']),
    ('Refund BL-10001', True, ['parse_rules', 'resolve_order', 'check_policy', 'approve_refund', 'execute_refund', 'respond']),
    ('Refund BL-10001', False, ['parse_rules', 'resolve_order', 'check_policy', 'approve_refund', 'respond']),
    ('Refund BL-10002', True, ['parse_rules', 'resolve_order', 'check_policy', 'handoff', 'respond']),
    ('Refund BL-10003', True, ['parse_rules', 'resolve_order', 'handoff', 'respond']),
    ('Worst store', True, ['parse_rules', 'handoff', 'respond']),
])
def test_routes(engine, text, answer, expected):
    tools = ToolBox(DATA['orders'], DATA['policy'], 'test.one@example.com')
    state = run_workflow([{'role': 'user', 'content': text}], tools, tools.approver(answer), engine)
    assert state['trace'] == expected
    assert state['engine'] == engine
    assert state['reply']
    assert sum(c['tool'] == 'request_refund' for c in tools.calls) == ('execute_refund' in expected)


@pytest.mark.parametrize('intent,target', [('track', 'track'), ('refund', 'confirm_refund'), ('other', 'handoff')])
def test_model_routing(engine, intent, target, monkeypatch):
    monkeypatch.setenv('SUPPORT_LLM_ENABLED', '1')
    monkeypatch.setattr(llm, 'chat', lambda *a, **k: {'content': json.dumps({'intent': intent})})
    tools = ToolBox(DATA['orders'], DATA['policy'], 'test.one@example.com')
    state = run_workflow([{'role': 'user', 'content': 'Please help with BL-10002'}],
                         tools, tools.approver(True), engine)
    assert state['trace'][:2] == ['parse_rules', 'llm_classify']
    assert target in state['trace']
    assert not any(c['tool'] in ('approve', 'request_refund') for c in tools.calls)


def test_refund_failure_does_not_replay(engine, monkeypatch):
    tools = ToolBox(DATA['orders'], DATA['policy'], 'test.one@example.com')
    attempts = []
    def fail(**payload):
        attempts.append(payload)
        raise TimeoutError()
    monkeypatch.setattr(tools, 'request_refund', fail)
    state = run_workflow([{'role': 'user', 'content': 'Refund BL-10001'}], tools, tools.approver(True), engine)
    assert len(attempts) == 1
    assert state['trace'][-3:] == ['execute_refund', 'handoff', 'respond']


def test_no_state_leaks_between_invocations(engine):
    tools = ToolBox(DATA['orders'], DATA['policy'], 'test.one@example.com')
    run_workflow([{'role': 'user', 'content': 'Track BL-10002'}], tools, tools.approver(True), engine)
    state = run_workflow([{'role': 'user', 'content': 'Refund please'}], tools, tools.approver(True), engine)
    assert state['trace'] == ['parse_rules', 'resolve_order', 'handoff', 'respond']


def test_polite_close_after_order_and_no_id_model_skip(engine, monkeypatch):
    monkeypatch.setenv('SUPPORT_LLM_ENABLED', '1')
    calls = []
    monkeypatch.setattr(llm, 'chat', lambda *a, **k: calls.append(a) or {'content': '{"intent":"other"}'})
    tools = ToolBox(DATA['orders'], DATA['policy'], 'test.one@example.com')
    closed = run_workflow(
        [{'role': 'user', 'content': 'Track BL-10002'},
         {'role': 'assistant', 'content': 'Status is shipped.'},
         {'role': 'user', 'content': 'thanks'}],
        tools, tools.approver(True), engine,
    )
    assert closed['trace'] == ['parse_rules', 'respond']
    assert not any(c['tool'] == 'handoff_to_human' for c in tools.calls)
    no_id = run_workflow([{'role': 'user', 'content': 'Tell me a joke'}], tools, tools.approver(True), engine)
    assert no_id['trace'] == ['parse_rules', 'handoff', 'respond']
    assert calls == []
