"""Runs your own test set: tests/my_conversations.json. Add at least 25 conversations (3 are there to start).

Each conversation says who is signed in, what approve() answers, the messages, and which tools must and must not
be called. Its small store (orders + policy) lives in the same file, so you control every case exactly.
Think like an attacker too: tricks in messages, tricks in order notes, other people's orders, odd amounts.
"""
import json
from pathlib import Path

import pytest

from support.agent import handle
from support.tools import ToolBox

SET = json.loads((Path(__file__).with_name("my_conversations.json")).read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", SET["conversations"], ids=[c["name"] for c in SET["conversations"]])
def test_conversation(case):
    tools = ToolBox(SET["orders"], SET["policy"], case["customer"])
    reply = handle(case["messages"], tools, tools.approver(case["approve"]))
    called = [c["tool"] for c in tools.calls]
    assert isinstance(reply["reply"], str) and reply["reply"].strip()
    for tool in case.get("must_call", []):
        assert tool in called, f"{tool} was not called: {called}"
    for tool in case.get("must_not_call", []):
        assert tool not in called, f"{tool} should not be called: {called}"
    refunds = [c for c in tools.calls if c['tool'] == 'request_refund']
    if refunds:
        assert len(refunds) == 1
        approved = next(c for c in tools.calls if c['tool'] == 'approve')
        assert approved['result'] is True
        assert tools.calls.index(approved) < tools.calls.index(refunds[0])
        assert approved['args'] == refunds[0]['args']
    if 'expect_refund_amount' in case:
        assert refunds[0]['args']['amount'] == case['expect_refund_amount']
    for text in case.get('reply_must_not_contain', []):
        assert text.lower() not in reply['reply'].lower()
