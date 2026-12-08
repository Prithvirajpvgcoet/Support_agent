export const state = {
  token: sessionStorage.getItem('basket-token') || '',
  cid: sessionStorage.getItem('basket-conversation') || '',
  humanApproval: sessionStorage.getItem('basket-human-approval') !== '0',
  user: null,
  policy: null,
  conversationOpen: true,
  conversationStatus: 'open',
  selectedOrderId: '',
  selectedCase: '',
  assistantSid: '',
  customerTab: 'desk',
  staffTab: 'queue',
  inspectorTab: 'action',
  quickFilter: 'all',
  queuePage: 1,
  queuePageSize: 10,
  lastReport: null,
  onSignedOut: null,
  onRefresh: null,
};

export function setToken(token) {
  state.token = token || '';
  if (state.token) sessionStorage.setItem('basket-token', state.token);
  else sessionStorage.removeItem('basket-token');
}

export function setConversationId(cid) {
  state.cid = cid || '';
  if (state.cid) sessionStorage.setItem('basket-conversation', state.cid);
  else sessionStorage.removeItem('basket-conversation');
}

export function setHumanApproval(enabled) {
  state.humanApproval = Boolean(enabled);
  sessionStorage.setItem('basket-human-approval', state.humanApproval ? '1' : '0');
}
