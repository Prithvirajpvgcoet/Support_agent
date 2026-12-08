import { api, run, setNotice, showToast } from '/js/api.js';
import { el, renderRuleChips, text } from '/js/dom.js';
import { state } from '/js/state.js';

export function renderReport(report) {
  state.lastReport = report;
  const root = el('assistant-report');
  root.replaceChildren();

  const policy = report.policy_evaluation || {};
  const details = text(root, undefined, 'details', 'report-block');
  text(details, 'Policy checks & customer draft', 'summary', 'small-text');
  if (policy.conditions && policy.conditions.length) {
    renderRuleChips(details, policy.conditions);
  } else {
    text(details, 'No stored policy evaluation yet.', 'p', 'small-text muted');
  }
  if (report.draft_customer_response) {
    text(details, report.draft_customer_response, 'p', 'draft-response');
  }

  el('assistant-actions-bar').hidden = !report.draft_customer_response;
  el('assistant-feedback').hidden = !state.assistantSid;
}

export async function loadAssistantMessages() {
  if (!state.assistantSid) return;
  const result = await api('staff/assistant/sessions/' + state.assistantSid);
  el('assistant-messages').replaceChildren();
  for (const message of result.messages || []) {
    const bubble = text(el('assistant-messages'), undefined, 'div', 'assistant-message ' + message.role);
    text(bubble, message.role === 'staff' ? 'You' : 'AI Assistant', 'span', 'message-author');
    text(bubble, message.content, 'div', 'message-content');
  }
  const lastFeedback = (result.feedback || [])[0];
  el('assistant-feedback-status').textContent = lastFeedback ? `Recorded: ${lastFeedback.outcome}` : '';
}

export async function openAssistant(escalationId) {
  const result = await api('staff/assistant/sessions', { escalation_id: escalationId });
  state.assistantSid = result.id;
  el('assistant').hidden = false;
  el('assistant-case').replaceChildren();
  text(el('assistant-case'), result.answer, 'p', 'assistant-answer');
  renderReport(result.report);
  await loadAssistantMessages();
  el('assistant').scrollIntoView({ behavior: 'smooth', block: 'nearest' });
}

export function resetAssistant() {
  state.assistantSid = '';
  state.lastReport = null;
  el('assistant').hidden = true;
  el('assistant-feedback-status').textContent = '';
  const noteInput = el('assistant-feedback-note');
  if (noteInput) noteInput.value = '';
}

export function initAssistant() {
  el('close-assistant').onclick = resetAssistant;

  el('assistant-form').onsubmit = event => {
    event.preventDefault();
    run(async () => {
      const result = await api('staff/assistant/sessions/' + state.assistantSid + '/messages', {
        content: event.target.content.value,
      });
      event.target.reset();
      renderReport(result.report);
      await loadAssistantMessages();
    });
  };

  el('assistant-use-draft').onclick = () => {
    const draft = state.lastReport?.draft_customer_response;
    const resolveTarget = el('case-resolve-form')?.querySelector('textarea[name="reason"]');
    const replyTarget = el('case-form')?.querySelector('textarea[name="content"]');
    if (!draft || (!resolveTarget && !replyTarget)) return;
    if (resolveTarget && resolveTarget.disabled) {
      setNotice('This case is already resolved.');
      return;
    }
    if (resolveTarget) resolveTarget.value = draft;
    if (replyTarget) replyTarget.value = draft;
    el('case-workspace').hidden = false;
    el('case-empty-state').hidden = true;
    const actionTab = el('inspector-tab-action');
    const threadTab = el('inspector-tab-thread');
    if (actionTab && threadTab) {
      actionTab.hidden = false;
      threadTab.hidden = true;
      for (const b of document.querySelectorAll('[data-inspector-tab]')) {
        b.classList.toggle('active', b.dataset.inspectorTab === 'action');
      }
    }
    (resolveTarget || replyTarget).focus();
    (resolveTarget || replyTarget).scrollIntoView({ behavior: 'smooth', block: 'center' });
    showToast('Draft inserted into resolution box', 'success');
  };

  for (const btn of document.querySelectorAll('[data-feedback]')) {
    btn.onclick = () => run(async () => {
      if (!state.assistantSid) return;
      const outcome = btn.dataset.feedback;
      const notes = el('assistant-feedback-note')?.value.trim() || '';
      await api('staff/assistant/sessions/' + state.assistantSid + '/feedback', { outcome, notes });
      el('assistant-feedback-status').textContent = `Recorded: ${outcome}`;
    }, { toast: 'AI feedback recorded' });
  }
}
