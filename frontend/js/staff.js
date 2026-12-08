import { api, run } from '/js/api.js';
import { openAssistant, resetAssistant } from '/js/assistant.js';
import { button, el, formatMoney, renderRuleChips, renderTraceCalls, statusPill, text } from '/js/dom.js';
import { state } from '/js/state.js';

export function closeCaseInspector() {
  el('case-workspace').hidden = true;
  el('case-empty-state').hidden = false;
  state.selectedCase = '';
  resetAssistant();
}

export function setStaffTab(tab) {
  state.staffTab = tab === 'history' ? 'resolved' : tab;
  el('staff-tab-queue').hidden = state.staffTab !== 'queue';
  el('staff-tab-resolved').hidden = state.staffTab !== 'resolved';

  for (const btn of document.querySelectorAll('[data-staff-tab]')) {
    btn.classList.toggle('active', btn.dataset.staffTab === state.staffTab);
  }
}

export function setInspectorTab(tab) {
  state.inspectorTab = tab;
  el('inspector-tab-action').hidden = tab !== 'action';
  el('inspector-tab-thread').hidden = tab !== 'thread';
  for (const btn of document.querySelectorAll('[data-inspector-tab]')) {
    btn.classList.toggle('active', btn.dataset.inspectorTab === tab);
  }
}

function renderSlaBadge(parent, slaDueAt, status) {
  if (!slaDueAt || status === 'resolved') return;
  const dueMs = Date.parse(slaDueAt.includes('T') ? slaDueAt : slaDueAt.replace(' ', 'T') + 'Z');
  if (Number.isNaN(dueMs)) return;
  const diffHrs = Math.round((dueMs - Date.now()) / 3600000);
  const pill = document.createElement('span');
  if (diffHrs < 0) {
    pill.className = 'sla-pill overdue';
    pill.textContent = `Overdue ${Math.abs(diffHrs)}h`;
  } else if (diffHrs <= 4) {
    pill.className = 'sla-pill soon';
    pill.textContent = `Due in ${Math.max(1, diffHrs)}h`;
  } else {
    pill.className = 'sla-pill';
    pill.textContent = `Due in ${diffHrs}h`;
  }
  parent.append(pill);
}

function renderAlertPipeline(card, status) {
  const bar = text(card, undefined, 'div', 'alert-pipeline');
  if (status === 'failed') {
    text(bar, '1. Created', 'div', 'alert-step done');
    text(bar, '2. Submitted', 'div', 'alert-step done');
    text(bar, '3. Failed (retry)', 'div', 'alert-step failed');
    return;
  }
  if (status === 'uncertain') {
    text(bar, '1. Created', 'div', 'alert-step done');
    text(bar, '2. Submitted', 'div', 'alert-step done');
    text(bar, '3. Uncertain', 'div', 'alert-step uncertain');
    return;
  }
  const stepIdx = status === 'submitted' || status === 'legacy_recorded' ? 2 : status === 'acknowledged' ? 1 : 0;
  ['1. Created', '2. Acknowledged', '3. Submitted'].forEach((label, idx) => {
    text(bar, label, 'div', 'alert-step' + (idx <= stepIdx ? ' done' : ''));
  });
}

export async function openCase(id, { loadAi = true } = {}) {
  const switched = state.selectedCase !== id;
  if (switched) resetAssistant();
  state.selectedCase = id;
  const data = await api('staff/' + id);
  const item = data.case;

  el('case-empty-state').hidden = true;
  el('case-workspace').hidden = false;
  const detailCol = el('case-workspace').closest('.detail-column');
  if (detailCol && switched) detailCol.scrollTop = 0;
  el('case-title').textContent = 'Case ' + id.slice(0, 10);
  el('case-summary').replaceChildren();
  text(el('case-summary'), `${item.customer_name} · ${item.customer_email} · ${item.status}`, 'p');
  text(el('case-summary'), 'Escalated because: ' + item.reason, 'p');
  text(el('case-summary'), item.assigned_staff ? 'Assigned to: ' + item.assigned_staff : 'Unassigned — actions below auto-assign to you', 'p', 'muted');

  const decisionBox = el('case-decision-box');
  decisionBox.replaceChildren();
  if (item.status === 'open' && data.order && !data.order.already_approved) {
    decisionBox.hidden = false;
    text(decisionBox, `Refund decision · ${data.order.order_id} (${formatMoney(data.order.amount_paid)} · ${data.order.status})`, 'strong', 'small-text');
    const row = text(decisionBox, undefined, 'div', 'row-actions');
    const amtInput = document.createElement('input');
    amtInput.type = 'number';
    amtInput.step = '0.01';
    amtInput.min = '1';
    amtInput.max = String(data.order.amount_paid);
    amtInput.value = String(data.order.amount_paid);
    amtInput.setAttribute('aria-label', 'Refund amount');
    const noteInput = document.createElement('input');
    noteInput.type = 'text';
    noteInput.placeholder = 'Optional note to customer...';
    noteInput.setAttribute('aria-label', 'Decision note');
    row.append(amtInput, noteInput);
    button(row, 'Approve refund', () => run(async () => {
      await api(`staff/${id}/refund-decision`, { decision: 'approve', amount: Number(amtInput.value), notes: noteInput.value.trim() });
      closeCaseInspector();
      await renderStaff();
    }, { toast: 'Refund approved & moved to Resolved' }), 'primary small-button');
    button(row, 'Reject refund', () => run(async () => {
      await api(`staff/${id}/refund-decision`, { decision: 'reject', amount: Number(amtInput.value), notes: noteInput.value.trim() });
      closeCaseInspector();
      await renderStaff();
    }, { toast: 'Refund rejected & moved to Resolved' }), 'secondary small-button');
  } else {
    decisionBox.hidden = true;
  }

  text(
    el('case-summary'),
    item.status === 'resolved'
      ? 'Resolved. Moved to Resolved & History and the customer was notified.'
      : data.order && !data.order.already_approved
        ? 'Ready: click Approve/Reject refund below, or write a reply and click Send & mark resolved.'
        : 'Ready: write your reply below and click Send & mark resolved.',
    'p',
    'case-next-step',
  );

  el('inspector-msg-count').textContent = String(data.messages.length);
  const active = item.status === 'open';
  const tabsBar = el('case-workspace').querySelector('.inspector-tabs');
  if (tabsBar) tabsBar.hidden = !active;
  setInspectorTab(active ? (state.inspectorTab || 'action') : 'thread');
  el('case-messages').replaceChildren();
  if (!data.messages.length) text(el('case-messages'), 'No messages yet.', 'p', 'muted');
  for (const row of data.messages) {
    text(el('case-messages'), `${row.role === 'staff' ? 'Support specialist' : row.role}: ${row.content}`, 'p', 'case-timeline-item');
  }

  el('case-refunds').replaceChildren();
  if (!data.refunds.length) {
    text(el('case-refunds'), 'No refund records linked to this case.', 'p', 'muted');
  } else {
    for (const row of data.refunds) {
      const box = text(el('case-refunds'), undefined, 'div', 'case-timeline-item');
      const head = text(box, undefined, 'div', 'row-between');
      text(head, `${row.order_id} · ${formatMoney(row.amount)}`, 'strong');
      head.append(statusPill(row.alert_status || row.status));
      text(box, `Decision: ${row.outcome || 'No policy decision'}${row.reference ? ' · Ref ' + row.reference : ''}`, 'p', 'small-text muted');
      if (row.rule_results) renderRuleChips(box, row.rule_results);
    }
  }

  el('case-actions').replaceChildren();
  if (!data.actions.length) text(el('case-actions'), 'No staff actions yet.', 'p', 'muted');
  for (const row of data.actions) {
    text(el('case-actions'), `${row.action.replaceAll('_', ' ')}: ${row.reason || ''}`, 'p', 'case-timeline-item');
  }

  el('case-form').hidden = !active;
  el('case-resolve-form').hidden = !active;
  el('case-assign').hidden = !active || item.assigned_staff === state.user?.id;
  el('case-ai').hidden = !active;
  for (const control of el('case-form').querySelectorAll('textarea,button')) control.disabled = !active;
  for (const control of el('case-resolve-form').querySelectorAll('textarea,button')) control.disabled = !active;

  el('case-priority').value = item.priority || 'normal';
  el('case-priority').disabled = !active;

  for (const card of el('queue').querySelectorAll('.case-card')) {
    card.classList.toggle('selected', card.dataset.caseId === id);
  }

  if (loadAi && !state.assistantSid) {
    await openAssistant(id);
  }
}

function renderPendingApprovals(approvals) {
  const root = el('pending-approvals-list');
  const section = el('pending-approvals-section');
  root.replaceChildren();
  const pending = (approvals || []).filter(item => item.status === 'pending');

  if (!pending.length) {
    section.hidden = false;
    text(root, 'No policy-approved refunds awaiting approval right now.', 'p', 'small-text muted');
    return;
  }
  section.hidden = false;

  for (const item of pending) {
    const card = text(root, undefined, 'article', 'approval-card');
    const head = text(card, undefined, 'div', 'row-between');
    text(head, `${item.order_id} · ${formatMoney(item.amount)} (${item.customer_name || item.customer_email})`, 'strong');
    head.append(statusPill(item.status));
    text(card, item.reason, 'p', 'small-text muted');
    if (item.has_note || item.injection_detected) {
      text(card, 'Order note / injection text isolated from policy check', 'span', 'safety-badge');
    }
    renderRuleChips(card, item.rule_results);

    const actions = text(card, undefined, 'div', 'row-actions');
    const noteInput = document.createElement('input');
    noteInput.type = 'text';
    noteInput.placeholder = 'Optional note...';
    noteInput.style.width = '180px';
    noteInput.style.padding = '6px 9px';
    actions.append(noteInput);

    button(actions, 'Approve & execute refund', () => run(async () => {
      await api(`staff/approvals/${item.id}/decide`, { decision: 'approve', notes: noteInput.value.trim() });
      await renderStaff();
    }, { toast: 'Refund approved & alert created' }), 'primary small-button');

    button(actions, 'Reject refund', () => run(async () => {
      await api(`staff/approvals/${item.id}/decide`, { decision: 'reject', notes: noteInput.value.trim() });
      await renderStaff();
    }, { toast: 'Refund request rejected' }), 'secondary small-button');
  }
}

function renderResolvedTab(resolvedCases, allApprovals) {
  const casesRoot = el('resolved-cases-list');
  const approvalsRoot = el('decided-approvals-list');
  const decided = (allApprovals || []).filter(item => item.status !== 'pending');

  const badge = el('nav-resolved-badge');
  const resolvedCount = (resolvedCases || []).length + decided.length;
  badge.textContent = String(resolvedCount);
  badge.hidden = resolvedCount === 0;

  casesRoot.replaceChildren();
  if (!(resolvedCases || []).length) {
    text(casesRoot, 'No resolved escalations yet.', 'p', 'empty-state');
  } else {
    for (const item of resolvedCases) {
      const card = text(casesRoot, undefined, 'article', 'case-card');
      const head = text(card, undefined, 'div', 'case-head');
      text(head, item.reason, 'h3');
      head.append(statusPill(item.status));
      text(card, `${item.priority || 'normal'} priority · resolved ${item.resolved_at || ''}`, 'p', 'small-text muted');
      const latest = [...(item.history || [])].reverse().find(m => m.role === 'staff' || m.role === 'user');
      if (latest) text(card, `Latest (${latest.role}): ${latest.content}`, 'p', 'small-text');
      button(card, 'Inspect case', () => run(async () => {
        setStaffTab('queue');
        await openCase(item.id, { loadAi: false });
      }), 'secondary small-button');
    }
  }

  approvalsRoot.replaceChildren();
  if (!decided.length) {
    text(approvalsRoot, 'No decided refund approvals yet.', 'p', 'empty-state');
  } else {
    for (const item of decided) {
      const card = text(approvalsRoot, undefined, 'article', 'approval-card');
      const head = text(card, undefined, 'div', 'row-between');
      text(head, `${item.order_id} · ${formatMoney(item.amount)} (${item.customer_name || item.customer_email})`, 'strong');
      head.append(statusPill(item.status));
      text(card, [item.decided_by ? `By ${item.decided_by}` : '', item.decided_at || '', item.decided_notes || ''].filter(Boolean).join(' · '), 'p', 'small-text muted');
      if (item.refund_request_id) text(card, `Refund ID: ${item.refund_request_id}`, 'p', 'small-text mono');
    }
  }
}

function renderRefundAlerts(alerts) {
  const root = el('refund-alerts-list');
  root.replaceChildren();
  const actionable = alerts.filter(item => ['created', 'acknowledged', 'failed', 'uncertain'].includes(item.status)).length;
  const badge = el('nav-alerts-badge');
  badge.textContent = String(actionable);
  badge.hidden = actionable === 0;

  if (!alerts.length) {
    text(root, 'No refund alerts match this filter.', 'p', 'empty-state');
    return;
  }

  for (const alert of alerts) {
    const card = text(root, undefined, 'article', 'alert-row');
    const head = text(card, undefined, 'div', 'row-between');
    text(head, `${alert.id} · ${alert.order_id || alert.refund_request_id} (${formatMoney(alert.amount)})`, 'strong');
    head.append(statusPill(alert.status));
    renderAlertPipeline(card, alert.status);
    text(card, [alert.customer_name, alert.customer_email, `Attempts: ${alert.attempt_count || 0}`, alert.external_reference ? `Ref: ${alert.external_reference}` : ''].filter(Boolean).join(' · '), 'p', 'small-text muted');
    if (alert.notes) text(card, alert.notes, 'p', 'small-text');
    if (alert.last_error) text(card, 'Last error: ' + alert.last_error, 'p', 'small-text report-warning');

    const actions = text(card, undefined, 'div', 'row-actions');
    const transition = (endpoint, payload = {}, toastMsg = 'Alert updated') => run(async () => {
      await api(`refund-alerts/${alert.id}/${endpoint}`, payload);
      await renderStaff();
    }, { toast: toastMsg });

    if (alert.status === 'created') {
      button(actions, 'Acknowledge', () => transition('acknowledge', { reason: 'Acknowledged by staff' }, 'Alert acknowledged'), 'secondary small-button');
      button(actions, 'Submit for payout', () => transition('submit', { external_reference: 'SIM-' + alert.id.slice(-6) }, 'Alert submitted for payout'), 'primary small-button');
    } else if (alert.status === 'acknowledged' || alert.status === 'uncertain') {
      button(actions, 'Submit for payout', () => transition('submit', { external_reference: 'SIM-' + alert.id.slice(-6) }, 'Alert submitted for payout'), 'primary small-button');
    }
    if (alert.status === 'submitted' || alert.status === 'uncertain') {
      const reasonInput = document.createElement('input');
      reasonInput.type = 'text';
      reasonInput.placeholder = 'Failure reason...';
      reasonInput.style.width = '180px';
      reasonInput.style.padding = '6px 9px';
      actions.append(reasonInput);
      button(actions, 'Mark failed', () => transition('fail', { reason: reasonInput.value.trim() || 'Reported failed by staff' }, 'Alert marked failed'), 'secondary small-button');
    }
    if (alert.status === 'failed') {
      button(actions, 'Retry alert', () => transition('retry', { reason: 'Queued for retry by staff' }, 'Alert queued for retry'), 'primary small-button');
    }

    if ((alert.attempts || []).length) {
      const details = text(card, undefined, 'details');
      text(details, `Attempt history (${alert.attempts.length})`, 'summary', 'small-text');
      for (const att of alert.attempts) {
        text(details, `${att.created_at} · ${att.outcome}${att.external_reference ? ' · ' + att.external_reference : ''}${att.error ? ' · ' + att.error : ''}`, 'p', 'small-text muted');
      }
    }
  }
}

export async function renderStaff() {
  el('customer').hidden = true;
  el('customer-notifications').hidden = true;
  el('staff').hidden = false;
  setStaffTab(state.staffTab || 'queue');

  const params = new URLSearchParams({
    status: 'open',
    page: String(state.queuePage),
    page_size: String(state.queuePageSize),
  });
  const priority = el('queue-priority')?.value || '';
  const q = el('queue-search')?.value.trim() || '';
  const ownerFilter = el('queue-owner')?.value || '';
  if (priority) params.set('priority', priority);
  if (q) params.set('q', q);
  if (ownerFilter === 'mine' && state.user?.id) params.set('assigned_staff', state.user.id);

  const alertStatus = el('alerts-status')?.value || '';
  const alertQuery = alertStatus ? '?status=' + encodeURIComponent(alertStatus) : '';

  const [operations, queueResponse, resolvedResponse, alerts, allApprovals] = await Promise.all([
    api('operations'),
    api('staff?' + params.toString()),
    api('staff?status=resolved&page=1&page_size=25'),
    api('refund-alerts' + alertQuery),
    api('staff/approvals'),
  ]);

  const rawQueue = Array.isArray(queueResponse) ? queueResponse : (queueResponse.items || []);
  const queue = rawQueue.filter(item => {
    if (state.quickFilter === 'unassigned') return !item.assigned_staff;
    if (state.quickFilter === 'replied') return item.last_message_role === 'user';
    if (state.quickFilter === 'urgent') return item.priority === 'urgent' || item.priority === 'high';
    return true;
  });
  const pagination = queueResponse.pagination || { page: 1, pages: 1, total: queue.length };
  const resolvedList = Array.isArray(resolvedResponse) ? resolvedResponse : (resolvedResponse.items || []);
  const approvalsList = Array.isArray(allApprovals) ? allApprovals : (allApprovals.items || []);
  const pendingApprovals = approvalsList.filter(a => a.status === 'pending');

  const navBadge = el('nav-approvals-badge');
  const totalNeedsAttention = pendingApprovals.length + (operations.open_escalations || 0);
  navBadge.textContent = String(totalNeedsAttention);
  navBadge.hidden = totalNeedsAttention === 0;

  el('metrics').replaceChildren();
  const metrics = [
    ['Pending approvals', operations.pending_approvals ?? pendingApprovals.length, 'Awaiting approve()'],
    ['Open escalations', operations.open_escalations, 'Exceeded rules'],
    ['Resolved cases', resolvedList.length, 'Closed by staff'],
    ['Refund alerts', operations.alerts_created, 'Payment handoff'],
  ];
  for (const [label, value, note] of metrics) {
    const card = text(el('metrics'), undefined, 'article', 'metric-card');
    text(card, label, 'span', 'metric-label');
    text(card, value, 'strong', 'metric-value');
    text(card, note, 'span', 'metric-note');
  }

  renderPendingApprovals(pendingApprovals);

  el('queue').replaceChildren();
  if (!queue.length) text(el('queue'), 'No pending cases match the current filters.', 'p', 'empty-state');
  for (const item of queue) {
    const prio = item.priority || 'normal';
    const card = text(el('queue'), undefined, 'article', `case-card priority-${prio}` + (item.id === state.selectedCase ? ' selected' : ''));
    card.dataset.caseId = item.id;
    const head = text(card, undefined, 'div', 'case-head');
    const title = text(head, item.reason, 'h3');
    title.title = item.reason;
    const badgeWrap = text(head, undefined, 'div', 'row-actions');
    renderSlaBadge(badgeWrap, item.sla_due_at, item.status);
    badgeWrap.append(statusPill(item.status));

    text(card, [
      item.order_id ? `${item.order_id} (${formatMoney(item.order_amount)})` : '',
      item.customer_name || item.customer_email || '',
      `${prio} priority`,
    ].filter(Boolean).join(' · '), 'p', 'small-text muted');
    const latest = [...(item.history || [])].reverse().find(message => message.role === 'user');
    if (latest) text(card, '“' + latest.content + '”', 'blockquote');

    const evidence = [...(item.history || [])].reverse().find(message => message.trace);
    if (evidence) {
      const detail = text(card, undefined, 'div', 'case-evidence');
      text(detail, evidence.classifier === 'model' ? 'Agent fallback used' : 'Rules engine used', 'span', 'evidence-label');
      text(detail, evidence.trace.replaceAll('"', '').replaceAll('[', '').replaceAll(']', '').replaceAll(',', ' → '), 'span', 'evidence-value');
      const calls = renderTraceCalls(evidence);
      if (calls) detail.append(calls);
    }

    text(
      card,
      item.status === 'resolved'
        ? 'Completed'
        : item.last_message_role === 'user'
          ? 'Customer replied — needs review'
          : item.assigned_staff
            ? 'Assigned — awaiting staff action'
            : 'Unassigned — claim this case',
      'p',
      'case-next-step',
    );
    button(card, 'Review case', () => run(() => openCase(item.id)), 'primary small-button');
  }

  const pagEl = el('queue-pagination');
  pagEl.replaceChildren();
  pagEl.hidden = pagination.pages <= 1 && pagination.total <= state.queuePageSize;
  if (!pagEl.hidden) {
    button(pagEl, 'Previous', () => {
      if (state.queuePage > 1) {
        state.queuePage -= 1;
        run(renderStaff);
      }
    }, 'secondary small-button').disabled = pagination.page <= 1;
    text(pagEl, `Page ${pagination.page} of ${Math.max(1, pagination.pages)} (${pagination.total} cases)`, 'span', 'muted');
    button(pagEl, 'Next', () => {
      if (pagination.page < pagination.pages) {
        state.queuePage += 1;
        run(renderStaff);
      }
    }, 'secondary small-button').disabled = pagination.page >= pagination.pages;
  }

  renderResolvedTab(resolvedList, approvalsList);

  el('decisions').replaceChildren();
  if (!operations.decisions.length) text(el('decisions'), 'No refund decisions yet.', 'p', 'empty-state');
  for (const decision of operations.decisions) {
    const row = text(el('decisions'), undefined, 'article', 'decision-row');
    const head = text(row, undefined, 'div', 'row-between');
    text(head, `${decision.request_id.slice(0, 12)} · decided by ${decision.decided_by}`, 'strong', 'mono');
    head.append(statusPill(decision.outcome));
    text(row, decision.outcome === 'approved' ? 'Refund passed policy checks' : 'Refund blocked by policy', 'p', 'small-text muted');
    renderRuleChips(row, decision.rule_results);
  }

  renderRefundAlerts(Array.isArray(alerts) ? alerts : (alerts.items || []));
}

export function initStaff() {
  for (const btn of document.querySelectorAll('[data-staff-tab]')) {
    btn.onclick = () => setStaffTab(btn.dataset.staffTab);
  }
  for (const btn of document.querySelectorAll('[data-inspector-tab]')) {
    btn.onclick = () => setInspectorTab(btn.dataset.inspectorTab);
  }
  for (const btn of document.querySelectorAll('[data-quick-filter]')) {
    btn.onclick = () => {
      state.quickFilter = btn.dataset.quickFilter;
      for (const b of document.querySelectorAll('[data-quick-filter]')) {
        b.classList.toggle('active', b === btn);
      }
      state.queuePage = 1;
      run(renderStaff);
    };
  }
  el('refresh').onclick = () => run(state.onRefresh);
  for (const id of ['queue-priority', 'queue-owner']) {
    el(id).onchange = () => {
      state.queuePage = 1;
      run(renderStaff);
    };
  }
  let searchTimer;
  el('queue-search').oninput = () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      state.queuePage = 1;
      run(renderStaff);
    }, 250);
  };
  el('alerts-status').onchange = () => run(renderStaff);
  el('case-close').onclick = closeCaseInspector;
  el('case-assign').onclick = () => run(async () => {
    await api('staff/' + state.selectedCase + '/assign', { priority: el('case-priority').value });
    await Promise.all([openCase(state.selectedCase, { loadAi: false }), renderStaff()]);
  }, { toast: 'Case assigned to you' });
  el('case-priority').onchange = () => run(async () => {
    await api('staff/' + state.selectedCase + '/priority', { priority: el('case-priority').value });
    await Promise.all([openCase(state.selectedCase, { loadAi: false }), renderStaff()]);
  }, { toast: 'Priority updated' });
  el('case-ai').onclick = () => run(() => openAssistant(state.selectedCase));
  el('case-form').onsubmit = event => {
    event.preventDefault();
    const action = event.submitter.value;
    run(async () => {
      await api('staff/' + state.selectedCase + '/' + action, {
        content: event.target.content.value,
        auto_claim: true,
      });
      event.target.reset();
      await Promise.all([openCase(state.selectedCase, { loadAi: false }), renderStaff()]);
    }, { toast: action === 'request-info' ? 'Information requested from customer' : 'Customer update sent' });
  };
  el('case-resolve-form').onsubmit = event => {
    event.preventDefault();
    run(async () => {
      await api('staff/' + state.selectedCase + '/resolve', {
        reason: event.target.reason.value,
        auto_claim: true,
      });
      event.target.reset();
      closeCaseInspector();
      await renderStaff();
    }, { toast: 'Case resolved & moved to Resolved tab' });
  };
}
