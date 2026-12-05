"""Interactive local sandbox: the operator plays customer and human approver."""
import argparse
import json
from pathlib import Path

from support.workflow import run_workflow
from support.classify import enabled
from support.tools import ToolBox


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--generated', action='store_true', help='Use generated assignment data')
    parser.add_argument('--customer', help='An order owner email from the selected store')
    parser.add_argument('--engine', choices=['auto', 'native', 'langgraph'], default='auto',
                        help='auto uses LangGraph when installed, otherwise the shared-state native runner')
    parser.add_argument('--auto-approve', action='store_true',
                        help='Demo only: automatically approve refunds that pass the store policy')
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    if args.generated:
        if not args.customer:
            parser.error('--generated requires --customer (an owner from data/orders.json)')
        tools = ToolBox.from_data(args.customer)
    else:
        data = json.loads((root / 'tests/my_conversations.json').read_text(encoding='utf-8'))
        tools = ToolBox(data['orders'], data['policy'], args.customer or 'test.one@example.com')
        print('Synthetic demo orders: BL-10001 delivered, BL-10002 shipped, BL-10003 belongs to someone else.')
    print('LLM fallback: ' + ('enabled' if enabled() else 'disabled'))
    print('Type a message, /reset for a new conversation, or /quit. Refunds are simulated.')
    if args.auto_approve:
        from support.autoapprove import auto_approver
        approve_fn = auto_approver(tools)
        print('Automatic approval: enabled (policy-only demo mode)')
    else:
        print('You play both customer and approver here; production must separate these roles.')

        def approve_fn(payload):
            print('HUMAN APPROVAL REQUIRED: ' + json.dumps(payload))
            answer = input('Approve this exact refund? Type yes to approve: ').strip().lower() == 'yes'
            return tools.approver(answer)(payload)
    history = []

    while True:
        try:
            text = input('\nCustomer> ').strip()
            if text == '/quit':
                break
            if text == '/reset':
                history.clear()
                # Keep tool history: clearing the screen must not allow duplicate refunds.
                print('Conversation cleared; transaction history retained.')
                continue
            history.append({'role': 'user', 'content': text})
            start = len(tools.calls)
            try:
                result = run_workflow(history, tools, approve_fn, engine=args.engine)
            except ModuleNotFoundError:
                print('Install LangGraph: python -m pip install -r requirements-langgraph.txt')
                break
            history.append({'role': 'assistant', 'content': result['reply']})
            print('Agent> ' + result['reply'])
            print('  Engine: ' + result['engine'] + ' | States: ' + ' -> '.join(result['trace']))
            for call in tools.calls[start:]:
                print('  ' + json.dumps({'tool': call['tool'], 'args': call['args']}))
        except (EOFError, KeyboardInterrupt):
            print('\nChat closed.')
            break


if __name__ == '__main__':
    main()
