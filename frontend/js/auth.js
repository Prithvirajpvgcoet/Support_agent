import { api, run } from '/js/api.js';
import { el } from '/js/dom.js';
import { setConversationId, setToken, state } from '/js/state.js';

export function signedOut() {
  setToken('');
  setConversationId('');
  state.user = null;
  state.policy = null;
  state.selectedOrderId = '';
  state.selectedCase = '';
  state.assistantSid = '';
  el('auth-view').hidden = false;
  el('login').hidden = false;
  el('customer').hidden = true;
  el('staff').hidden = true;
  el('customer-notifications').hidden = true;
  el('case-workspace').hidden = true;
  el('assistant').hidden = true;
  el('logout').hidden = true;
  el('user-badge').hidden = true;
  el('policy-bar').hidden = true;
}

export function showAuthenticatedUser(me, policy) {
  state.user = me;
  state.policy = policy || null;
  el('auth-view').hidden = true;
  el('login').hidden = true;
  el('logout').hidden = false;
  el('user-badge').textContent = `${me.name} · ${me.role}`;
  el('user-badge').hidden = false;
  if (policy) {
    const mode = policy.llm_enabled ? `Rules + LLM (${policy.llm_model})` : 'Rules only';
    el('policy-bar').textContent = `${policy.store} · Store date ${policy.today} · ${policy.refund_days}d window · ₹${policy.manager_limit} limit · ${mode}`;
    el('policy-bar').hidden = false;
  }
}

export function openArchitectureModal() {
  const summary = el('arch-policy-summary');
  if (state.policy) {
    const p = state.policy;
    summary.textContent = `Active store: ${p.store} · Store date: ${p.today} · Refund window: ${p.refund_days} days · Manager limit: ₹${p.manager_limit} · Classifier: ${p.llm_enabled ? 'Rules + ' + p.llm_model : 'Rules only'}`;
  } else {
    summary.textContent = 'Sign in to view live store policy parameters. Every refund obeys ownership, delivery status, refund window, and manager limit.';
  }
  el('architecture-modal').hidden = false;
}

export function closeArchitectureModal() {
  el('architecture-modal').hidden = true;
}

export function initAuth() {
  const loginForm = el('login');
  const registerBtn = loginForm.querySelector('button[value="register"]');

  el('how-it-works-btn').onclick = openArchitectureModal;
  el('arch-modal-close').onclick = closeArchitectureModal;
  el('architecture-modal').onclick = event => {
    if (event.target === el('architecture-modal')) closeArchitectureModal();
  };

  for (const btn of document.querySelectorAll('[data-fill-email]')) {
    btn.onclick = () => {
      loginForm.email.value = btn.dataset.fillEmail;
      loginForm.password.focus();
    };
  }

  loginForm.addEventListener('keydown', event => {
    if (event.key === 'Enter' && event.target.name === 'name' && registerBtn) {
      event.preventDefault();
      loginForm.requestSubmit(registerBtn);
    }
  });

  loginForm.onsubmit = event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.target));
    const isRegister = event.submitter?.value === 'register';
    run(async () => {
      const result = await api(isRegister ? 'register' : 'login', data);
      setToken(result.token);
      event.target.reset();
      await state.onRefresh();
    });
  };

  el('logout').onclick = () => run(async () => {
    await api('logout', {});
    signedOut();
  });
}
