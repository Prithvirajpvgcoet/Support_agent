import { el } from '/js/dom.js';
import { state } from '/js/state.js';

let busy = false;

export function isBusy() {
  return busy;
}

export function setNotice(message) {
  const node = el('notice');
  if (node) node.textContent = message;
}

export function showToast(message, type = 'info', duration = 3200) {
  const stack = el('toast-stack');
  if (!stack || !message) return;
  const item = document.createElement('div');
  item.className = 'toast ' + type;
  item.textContent = message;
  stack.append(item);
  setTimeout(() => item.remove(), duration);
}

export async function api(path, body) {
  const options = { headers: { Authorization: 'Bearer ' + state.token } };
  if (body !== undefined) {
    options.method = 'POST';
    options.headers['Content-Type'] = 'application/json';
    options.body = JSON.stringify(body);
  }
  const response = await fetch('/api/' + path, options);
  const data = await response.json();
  if (!response.ok) {
    if (response.status === 401 && state.onSignedOut) state.onSignedOut();
    throw Error(data.error || 'Unable to complete this request.');
  }
  return data;
}

export async function run(fn, { silent = false, toast = '' } = {}) {
  if (busy) return;
  busy = true;
  if (!silent) setNotice('Updating…');
  try {
    await fn();
    if (!silent) setNotice('Ready');
    if (toast) showToast(toast, 'success');
  } catch (error) {
    setNotice(error.message);
    if (!silent) showToast(error.message, 'error');
  } finally {
    busy = false;
  }
}
