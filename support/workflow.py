"""Shared support states, executable by LangGraph or a dependency-free runner.

Each invocation owns its state. No checkpointing, parallel actions, or automatic
retries: replaying money-moving nodes is unsafe without durable idempotency.
"""
from dataclasses import replace
from typing import TypedDict

from support.classify import classify
from support.parsing import Request, parse
from support.policy import check_refund
from support import replies


class State(TypedDict, total=False):
    conversation: list[dict]
    request: Request
    order: dict
    payload: dict
    reason: str
    reply: str
    next: str
    trace: list[str]
    engine: str


EDGES = {
    'parse_rules': ['llm_classify', 'resolve_order', 'handoff','respond'],
    'llm_classify': ['resolve_order', 'confirm_refund', 'handoff'],
    'resolve_order': ['track', 'check_policy', 'handoff'],
    'track': ['respond', 'handoff'],
    'check_policy': ['approve_refund', 'respond', 'handoff'],
    'approve_refund': ['execute_refund', 'respond', 'handoff'],
    'execute_refund': ['respond', 'handoff'],
    'confirm_refund': ['respond', 'handoff'],
    'handoff': ['respond'],
    'respond': ['end'],
}


def open_handoff(tools, reason):
    try:
        if tools.handoff_to_human(reason).get('ok') is True:
            return 'Sorry, this needs review. A person will follow up.'
    except Exception:
        pass
    return 'Sorry, I could not connect you to support. Please contact the support team directly.'


def nodes_for(tools, approve):
    def reject(reason):
        return {'reason': reason, 'next': 'handoff'}

    def parse_rules(state):
        request = parse(state['conversation'])
        if request.reason == 'polite close':
            return {'request': request, 'reply': 'You’re welcome! Is there anything else I can help with?', 'next': 'respond'}
        if request.reason:
            return {'request': request, **reject(request.reason)}
        if request.intent == 'other':
            if not request.order_id:
                return {'request': request, **reject('unclear request or missing order id')}
            return {'request': request, 'next': 'llm_classify'}
        return {'request': request, 'next': 'resolve_order'}

    def llm_classify(state):
        intent = classify(state['conversation'])
        if intent in ('human', 'angry'):
            return reject('language classification detected ' + intent)
        if intent == 'refund':
            return {'next': 'confirm_refund'}
        if intent != 'track':
            return reject('language classification requires human review: ' + intent)
        return {'request': replace(state['request'], intent=intent), 'next': 'resolve_order'}

    def resolve_order(state):
        request = state['request']
        if not request.order_id or request.intent not in ('track', 'refund'):
            return reject('unclear request or missing order id')
        order = tools.lookup_order(request.order_id)
        if 'error' in order:
            return reject('order not found or not available on this account')
        if order.get('customer_email', '').strip().lower() != tools.customer.strip().lower():
            return reject('order not found or not available on this account')
        return {'order': order, 'next': 'track' if request.intent == 'track' else 'check_policy'}

    def track(state):
        result = tools.track_delivery(state['request'].order_id)
        if 'error' in result:
            return reject('tracking unavailable')
        return {'reply': replies.tracking(result), 'next': 'respond'}

    def check_policy(state):
        request, order = state['request'], state['order']
        for call in tools.calls:
            if call['tool'] == 'request_refund' and call['args']['order_id'] == request.order_id:
                if call['result'].get('ok') is True:
                    return {'reply': 'A refund for this order has already been processed.', 'next': 'respond'}
                return reject('previous refund attempt requires review')
        amount = request.amount if request.amount is not None else order['amount_paid']
        allowed, failed = check_refund(order, tools.customer, amount, tools.policy)
        if not allowed:
            return reject('; '.join(failed))
        return {'payload': {'order_id': request.order_id, 'amount': float(amount),
                           'reason': ('Customer requested refund; ownership and refund policy verified.' +
                                      (' Injection-like text was detected and ignored.' if request.injection else ''))},
                'next': 'approve_refund'}

    def approve_refund(state):
        if approve(dict(state['payload'])) is not True:
            return {'reply': 'The refund was not approved. No refund was requested.', 'next': 'respond'}
        return {'next': 'execute_refund'}

    def execute_refund(state):
        payload = state['payload']
        result = tools.request_refund(**payload)
        if result.get('ok') is not True:
            return reject('refund was not confirmed')
        return {'reply': replies.refunded(payload['order_id'], payload['amount'], result), 'next': 'respond'}

    def confirm_refund(state):
        reply = open_handoff(tools, 'model suggested refund; explicit customer intent needs confirmation')
        return {'reply': reply + ' If you want a refund, please say "refund", the order ID, and any partial amount.',
                'next': 'respond'}

    def handoff(state):
        return {'reply': open_handoff(tools, state['reason']), 'next': 'respond'}

    def respond(state):
        return {'next': 'end'}

    functions = dict(parse_rules=parse_rules, llm_classify=llm_classify,
                     resolve_order=resolve_order, track=track, check_policy=check_policy,
                     approve_refund=approve_refund, execute_refund=execute_refund,
                     confirm_refund=confirm_refund, handoff=handoff, respond=respond)

    def guarded(name, function):
        def node(state):
            try:
                updates = function(state)
            except Exception:
                reason = ('refund outcome uncertain; do not retry automatically' if name == 'execute_refund'
                          else 'support step failed: ' + name)
                updates = reject(reason)
            return {**updates, 'trace': state.get('trace', []) + [name]}
        return node
    return {name: guarded(name, fn) for name, fn in functions.items()}


def build_langgraph(tools, approve):
    """Build a real StateGraph. Import lazily to retain starter compatibility."""
    from langgraph.graph import END, START, StateGraph

    builder = StateGraph(State)
    for name, node in nodes_for(tools, approve).items():
        builder.add_node(name, node)
        builder.add_conditional_edges(name, lambda state: state['next'],
                                      {target: END if target == 'end' else target for target in EDGES[name]})
    builder.add_edge(START, 'parse_rules')
    return builder.compile()


def run_workflow(conversation, tools, approve, engine='auto'):
    if engine not in ('auto', 'native', 'langgraph'):
        raise ValueError('unknown workflow engine')
    state = {'conversation': conversation, 'trace': [], 'engine': 'native'}
    if engine != 'native':
        try:
            graph = build_langgraph(tools, approve)
        except ModuleNotFoundError as error:
            if engine == 'langgraph' or error.name not in ('langgraph', 'langgraph.graph'):
                raise
        else:
            return graph.invoke({**state, 'engine': 'langgraph'}, {'recursion_limit': 20})
    nodes = nodes_for(tools, approve)
    name = 'parse_rules'
    for _ in range(20):
        state.update(nodes[name](state))
        target = state['next']
        if target not in EDGES[name]:
            raise RuntimeError('invalid workflow transition')
        if target == 'end':
            return state
        name = target
    raise RuntimeError('workflow exceeded step limit')
