import { api, isBusy, run } from '/js/api.js';
import { initAssistant } from '/js/assistant.js';
import { closeArchitectureModal, initAuth, showAuthenticatedUser, signedOut } from '/js/auth.js';
import { initCustomer, renderCustomer } from '/js/customer.js';
import { el } from '/js/dom.js';
import { initStaff, renderStaff } from '/js/staff.js';
import { resetAssistant } from '/js/assistant.js';
import { state } from '/js/state.js';

async function refresh() {
  const [me, policy] = await Promise.all([api('me'), api('policy')]);
  showAuthenticatedUser(me, policy);
  return me.role === 'staff' ? renderStaff() : renderCustomer();
}

state.onSignedOut = signedOut;
state.onRefresh = refresh;

initAuth();
initCustomer();
initStaff();
initAssistant();

// Expose api on window for automated browser verification checks.
window.api = api;

if (state.token) run(refresh);

document.addEventListener('keydown', event => {
  if (event.key !== 'Escape') return;
  if (!el('architecture-modal').hidden) {
    closeArchitectureModal();
  } else if (!el('order-detail-card').hidden) {
    el('order-detail-card').hidden = true;
    state.selectedOrderId = '';
  } else if (!el('case-workspace').hidden) {
    el('case-workspace').hidden = true;
    el('case-empty-state').hidden = false;
    state.selectedCase = '';
    resetAssistant();
  }
});

setInterval(() => {
  const activeTag = document.activeElement?.tagName;
  const typing = activeTag === 'TEXTAREA' || activeTag === 'INPUT' || activeTag === 'SELECT';
  if (state.token && !document.hidden && !el('staff').hidden && !isBusy() && !typing) {
    run(renderStaff, { silent: true });
  }
}, 12000);
