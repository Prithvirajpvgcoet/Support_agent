'use strict';
const el = id => document.getElementById(id);
let cid = sessionStorage.getItem('basket-conversation') || '', token = sessionStorage.getItem('basket-token') || '', conversationOpen = true, busy = false, assistantSid = '';

async function api(path, body) {
  const options = {headers: {Authorization: 'Bearer ' + token}};
  if (body !== undefined) { options.method = 'POST'; options.headers['Content-Type'] = 'application/json'; options.body = JSON.stringify(body); }
  const response = await fetch('/api/' + path, options), data = await response.json();
  if (!response.ok) { if (response.status === 401) signedOut(); throw Error(data.error || 'Unable to complete this request.'); }
  return data;
}
function text(parent, value, tag = 'p', className = '') { const node = document.createElement(tag); node.textContent = value; if (className) node.className = className; parent.append(node); return node; }
function button(parent, label, fn, className = 'secondary') { const node = text(parent, label, 'button', className); node.onclick = () => run(fn); return node; }
async function run(fn) { if (busy) return; busy = true; el('notice').textContent = 'Updating…'; try { await fn(); el('notice').textContent = 'Ready'; } catch (error) { el('notice').textContent = error.message; } finally { busy = false; } }
function signedOut() { sessionStorage.removeItem('basket-token'); sessionStorage.removeItem('basket-conversation'); token = ''; cid = ''; el('login').hidden = false; el('customer').hidden = true; el('staff').hidden = true; el('logout').hidden = true; }
function statusPill(value) { const span = document.createElement('span'); span.className = 'status status-' + value.replaceAll('_', '-'); span.textContent = value.replaceAll('_', ' '); return span; }
async function refresh() { const me = await api('me'); el('login').hidden = true; el('logout').hidden = false; return me.role === 'staff' ? renderStaff() : renderCustomer(); }

async function renderCustomer() {
  el('customer').hidden = false; el('staff').hidden = true;
  const [orders, refunds, history] = await Promise.all([api('orders'), api('refunds'), api('conversations')]);
  el('order-count').textContent = orders.length; el('orders').replaceChildren();
  if (!orders.length) text(el('orders'), 'No orders found.', 'p', 'muted');
  for (const order of orders) { const card = text(el('orders'), undefined, 'article', 'order-row'), head = text(card, undefined, 'div', 'row-between'); text(head, order.id, 'strong'); head.append(statusPill(order.status)); text(card, '₹' + Number(order.amount_paid).toLocaleString('en-IN') + ' paid', 'small', 'muted'); const actions = text(card, undefined, 'div', 'row-actions'); button(actions, 'Track', () => send('Track ' + order.id), 'link-button'); button(actions, 'Refund', () => send('Refund ' + order.id), 'link-button'); }
  el('refunds').replaceChildren(); if (!refunds.length) text(el('refunds'), 'No refund requests yet.', 'p', 'muted');
  for (const refund of refunds) { const card = text(el('refunds'), undefined, 'article', 'refund-row'), head = text(card, undefined, 'div', 'row-between'); text(head, refund.order_id, 'strong'); head.append(statusPill(refund.status)); text(card, '₹' + refund.amount, 'small', 'muted'); if (refund.reference) text(card, refund.reference, 'small', 'mono'); }
  el('history').replaceChildren(); for (const conversation of history) { const option = text(el('history'), conversation.created_at + ' · ' + conversation.status, 'option'); option.value = conversation.id; }
  if (!history.some(item => item.id === cid)) cid = history[0]?.id || ''; el('history').value = cid; sessionStorage.setItem('basket-conversation', cid);
  const conversation = cid ? await api('conversations/' + cid) : {messages: [], status: 'open'}; el('thread').replaceChildren(); if (!conversation.messages.length) text(el('thread'), 'Start with an order number or describe what you need help with.', 'p', 'empty-state');
  for (const message of conversation.messages) { const bubble = text(el('thread'), undefined, 'div', 'message ' + message.role); text(bubble, message.role === 'user' ? 'You' : 'Basket Lane Support', 'span', 'message-author'); text(bubble, message.content, 'div', 'message-content'); }
  conversationOpen = conversation.status === 'open'; el('chat').hidden = !conversationOpen; el('close').hidden = !cid || !conversationOpen; el('escalate').hidden = !cid || !conversationOpen;
}

function parseRules(value) { try { return Object.entries(JSON.parse(value)); } catch { return []; } }
function renderCalls(message) { try { const calls = JSON.parse(message.calls || '[]'); if (!calls.length) return; const details = document.createElement('details'); text(details, 'Technical trace', 'summary'); for (const call of calls) text(details, call.tool + ' · ' + JSON.stringify(call.args), 'div', 'trace-line'); return details; } catch { return null; } }

function renderReport(report) {
  const root = el('assistant-report'); root.replaceChildren();
  const overview = report.case_overview || {};
  const box = text(root, undefined, 'div', 'report-block');
  text(box, 'Case overview', 'h3');
  text(box, [overview.order_id, overview.request_id, overview.status, overview.amount ? '₹' + overview.amount : ''].filter(Boolean).join(' · '), 'p', 'report-summary');
  const policy = report.policy_evaluation || {};
  const policyBox = text(root, undefined, 'div', 'report-block'); text(policyBox, 'Policy evaluation', 'h3');
  if (policy.conditions) { const list = text(policyBox, undefined, 'div', 'rule-list'); for (const condition of policy.conditions) text(list, (condition.passed ? '✓ ' : '× ') + condition.rule, 'span', condition.passed ? 'rule-pass' : 'rule-fail'); }
  text(policyBox, 'Decision: ' + (policy.decision || 'unavailable') + ' · decided by ' + (policy.decided_by || 'policy engine'), 'p', 'muted');
  const assessment = report.assessment || {};
  const assessBox = text(root, undefined, 'div', 'report-block'); text(assessBox, 'Assistant assessment', 'h3'); text(assessBox, assessment.summary || 'No assessment available.', 'p');
  if ((assessment.missing_information || []).length) text(assessBox, 'Missing information: ' + assessment.missing_information.join(', '), 'p', 'report-warning');
  if ((assessment.inconsistencies || []).length) text(assessBox, 'Record conflicts: ' + assessment.inconsistencies.join(', '), 'p', 'report-warning');
  const actionBox = text(root, undefined, 'div', 'report-block'); text(actionBox, 'Recommended next actions', 'h3'); for (const action of report.recommended_actions || []) text(actionBox, action, 'p', 'action-item');
  const draftBox = text(root, undefined, 'div', 'report-block'); text(draftBox, 'Customer response draft', 'h3'); text(draftBox, report.draft_customer_response || 'No draft available.', 'p', 'draft-response');
}

async function openAssistant(escalationId) {
  const result = await api('staff/assistant/sessions', {escalation_id: escalationId});
  assistantSid = result.id; el('assistant').hidden = false; el('assistant-case').replaceChildren(); text(el('assistant-case'), result.answer, 'p', 'assistant-answer'); renderReport(result.report); await loadAssistantMessages(); el('assistant').scrollIntoView({behavior: 'smooth', block: 'start'});
}
async function loadAssistantMessages() {
  if (!assistantSid) return;
  const result = await api('staff/assistant/sessions/' + assistantSid); el('assistant-messages').replaceChildren();
  for (const message of result.messages) { const bubble = text(el('assistant-messages'), undefined, 'div', 'assistant-message ' + message.role); text(bubble, message.role === 'staff' ? 'You' : 'AI Assistant', 'span', 'message-author'); text(bubble, message.content, 'div', 'message-content'); }
}

async function renderStaff() {
  el('customer').hidden = true; el('staff').hidden = false;
  const status = el('queue-status')?.value || '';
  const [operations, queueResponse] = await Promise.all([api('operations'), api('staff' + (status ? '?status=' + encodeURIComponent(status) : ''))]);
  const queue = Array.isArray(queueResponse) ? queueResponse : (queueResponse.items || []);
  el('metrics').replaceChildren();
  const metrics = [['Open escalations', queue.filter(item => item.status === 'open').length, 'Needs attention'], ['Auto resolved', operations.auto_resolved, 'Handled by workflow'], ['Refund alerts', operations.alerts_created, 'Awaiting payment processing'], ['Recent decisions', operations.decisions.length, 'Policy checks']];
  for (const [label, value, note] of metrics) { const card = text(el('metrics'), undefined, 'article', 'metric-card'); text(card, label, 'span', 'metric-label'); text(card, value, 'strong', 'metric-value'); text(card, note, 'span', 'metric-note'); }
  el('queue').replaceChildren(); if (!queue.length) text(el('queue'), 'No escalations are waiting.', 'p', 'empty-state');
  for (const item of queue) { const card = text(el('queue'), undefined, 'article', 'case-card'), head = text(card, undefined, 'div', 'case-head'), title = text(head, item.reason, 'h3'); title.title = item.reason; head.append(statusPill(item.status)); text(card, (item.priority || 'normal') + ' priority · ' + (item.sla_due_at ? 'SLA ' + item.sla_due_at : 'SLA not assigned'), 'p', 'muted'); const latest = [...(item.history || [])].reverse().find(message => message.role === 'user'); if (latest) text(card, '“' + latest.content + '”', 'blockquote'); const evidence = [...(item.history || [])].reverse().find(message => message.trace); if (evidence) { const detail = text(card, undefined, 'div', 'case-evidence'); text(detail, evidence.classifier === 'model' ? 'Agent fallback used' : 'Rules engine used', 'span', 'evidence-label'); text(detail, evidence.trace.replaceAll('"', '').replaceAll('[', '').replaceAll(']', '').replaceAll(',', ' → '), 'span', 'evidence-value'); const calls = renderCalls(evidence); if (calls) detail.append(calls); } const actions = text(card, undefined, 'div', 'row-actions'); button(actions, 'Open AI case review', () => openAssistant(item.id), 'secondary small-button'); if (item.status === 'open') { const priority = document.createElement('select'); for (const value of ['low', 'normal', 'high', 'urgent']) { const option = text(priority, value, 'option'); option.value = value; option.selected = value === (item.priority || 'normal'); } priority.onchange = () => run(async () => { await api('staff/' + item.id + '/assign', {priority: priority.value}); await refresh(); }); actions.append(priority); button(actions, 'Ask customer', () => run(async () => { const content = window.prompt('What information should the customer provide?'); if (content) await api('staff/' + item.id + '/request-info', {content}); }), 'secondary small-button'); button(actions, 'Send update', () => run(async () => { const content = window.prompt('Customer-facing support update:'); if (content) await api('staff/' + item.id + '/reply', {content}); }), 'secondary small-button'); button(actions, 'Mark resolved', async () => { await api('staff/' + item.id + '/resolve', {}); await refresh(); }, 'primary small-button'); } }
  el('decisions').replaceChildren(); if (!operations.decisions.length) text(el('decisions'), 'No refund decisions yet.', 'p', 'empty-state');
  for (const decision of operations.decisions) { const row = text(el('decisions'), undefined, 'article', 'decision-row'), head = text(row, undefined, 'div', 'row-between'); text(head, decision.request_id.slice(0, 10), 'strong', 'mono'); head.append(statusPill(decision.outcome)); text(row, decision.outcome === 'approved' ? 'Refund passed policy checks' : 'Refund blocked by policy', 'p', 'muted'); const rules = text(row, undefined, 'div', 'rule-list'); for (const [rule, passed] of parseRules(decision.rule_results)) text(rules, (passed ? '✓ ' : '× ') + rule.replaceAll('_', ' '), 'span', passed ? 'rule-pass' : 'rule-fail'); }
}

async function send(content) { if (!cid || !conversationOpen) cid = (await api('conversations', {})).id; await api('conversations/' + cid + '/messages', {content}); el('chat').reset(); await refresh(); }
el('login').onsubmit = event => { event.preventDefault(); const data = Object.fromEntries(new FormData(event.target)); run(async () => { token = (await api(event.submitter?.value === 'register' ? 'register' : 'login', data)).token; sessionStorage.setItem('basket-token', token); event.target.reset(); await refresh(); }); };
el('chat').onsubmit = event => { event.preventDefault(); run(() => send(event.target.content.value)); };
el('new').onclick = () => run(async () => { cid = (await api('conversations', {})).id; await refresh(); });
el('history').onchange = event => run(async () => { cid = event.target.value; await refresh(); });
for (const id of ['close', 'escalate']) el(id).onclick = () => run(async () => { await api('conversations/' + cid + '/' + id, {}); await refresh(); });
el('logout').onclick = () => run(async () => { await api('logout', {}); signedOut(); }); el('refresh').onclick = () => run(refresh); if (token) run(refresh);
el('close-assistant').onclick = () => { el('assistant').hidden = true; assistantSid = ''; }; el('queue-status').onchange = () => run(renderStaff);
el('assistant-form').onsubmit = event => { event.preventDefault(); run(async () => { const result = await api('staff/assistant/sessions/' + assistantSid + '/messages', {content: event.target.content.value}); event.target.reset(); renderReport(result.report); await loadAssistantMessages(); }); };
setInterval(() => { if (token && !document.hidden && !el('staff').hidden) run(refresh); }, 10000);
