export const el = id => document.getElementById(id);

export function text(parent, value, tag = 'p', className = '') {
  const node = document.createElement(tag);
  if (value !== undefined && value !== null) node.textContent = value;
  if (className) node.className = className;
  parent.append(node);
  return node;
}

export function button(parent, label, fn, className = 'secondary', type = 'button') {
  const node = text(parent, label, 'button', className);
  node.type = type;
  node.onclick = fn;
  return node;
}

export function statusPill(value) {
  const safe = String(value || 'unknown');
  const span = document.createElement('span');
  span.className = 'status status-' + safe.replaceAll('_', '-');
  span.textContent = safe.replaceAll('_', ' ');
  return span;
}

export function parseJson(value, fallback = null) {
  try {
    return JSON.parse(value);
  } catch {
    return fallback;
  }
}

export function renderRuleChips(parent, ruleResults) {
  const entries = typeof ruleResults === 'string'
    ? Object.entries(parseJson(ruleResults, {}) || {})
    : Array.isArray(ruleResults)
      ? ruleResults.map(item => [item.rule, item.passed])
      : Object.entries(ruleResults || {});
  if (!entries.length) return null;
  const list = text(parent, undefined, 'div', 'rule-list');
  for (const [rule, passed] of entries) {
    text(list, (passed ? '✓ ' : '× ') + String(rule).replaceAll('_', ' '), 'span', passed ? 'rule-pass' : 'rule-fail');
  }
  return list;
}

export function renderTraceCalls(message) {
  const calls = parseJson(message.calls || '[]', []);
  if (!calls || !calls.length) return null;
  const details = document.createElement('details');
  text(details, 'Technical trace', 'summary');
  for (const call of calls) {
    text(details, call.tool + ' · ' + JSON.stringify(call.args), 'div', 'trace-line');
  }
  return details;
}

export function formatMoney(amount) {
  return '₹' + Number(amount || 0).toLocaleString('en-IN');
}
