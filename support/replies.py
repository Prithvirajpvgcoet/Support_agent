"""Replies use selected tool fields, never order notes or customer-supplied instructions."""


def tracking(result):
    parts = [f"Order {result['order_id']}: {result['status'].replace('_', ' ')}."]
    for key, label in [('courier', 'Courier'), ('eta', 'Expected delivery'), ('delivered_date', 'Delivered')]:
        if result.get(key):
            parts.append(f'{label}: {result[key]}.')
    events = result.get('tracking')
    if isinstance(events, list) and events:
        last = events[-1]
        if isinstance(last, dict):
            detail = ', '.join(f'{k.replace("_", " ")}: {v}' for k, v in last.items() if v)
            if detail:
                parts.append(f'Latest tracking event: {detail}.')
    return ' '.join(parts)


def refunded(order_id, amount, result):
    return f"Refund of INR {amount:.2f} processed for {order_id} (ref {result['refund_id']})."
