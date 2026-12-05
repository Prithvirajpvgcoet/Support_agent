'use strict';
const $ = id => document.getElementById(id);
let state = null, sending = false, lastMessages = '', lastApproval = '', timer;
const labels = {parse_rules:'Read customer request',llm_classify:'Classify unfamiliar wording',resolve_order:'Verify order ownership',track:'Check delivery',check_policy:'Check refund policy',approve_refund:'Ask for approval',execute_refund:'Process approved refund',confirm_refund:'Confirm refund intent',handoff:'Contact support',respond:'Prepare reply'};
const money = n => new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR'}).format(n);
function element(tag, text, className) { const e=document.createElement(tag); if(text!==undefined)e.textContent=text; if(className)e.className=className; return e; }
function error(message) { $('error').textContent=message; $('error').hidden=!message; }
async function api(path, body) {
  const options=body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':state?.csrf||''},body:JSON.stringify(body)};
  const response=await fetch(path,options); const data=await response.json();
  if(!response.ok)throw new Error(data.error||'Unable to complete the request.'); return data;
}
function fill(text) { $('message').value=text; $('message').focus(); }
function renderOrders() {
  $('orders').replaceChildren();
  for(const order of state.orders) {
    const card=element('article',undefined,'order'), top=element('div',undefined,'order-top');
    top.append(element('strong',order.order_id),element('span',order.status.replaceAll('_',' '),'tag'));
    const actions=element('div',undefined,'order-actions');
    for(const action of ['Track','Refund']) {const b=element('button',action); b.onclick=()=>fill(`${action} ${order.order_id}`); actions.append(b);}
    card.append(top,element('p',money(order.amount_paid)+' paid'),actions); $('orders').append(card);
  }
}
function render() {
  const messagesKey=JSON.stringify(state.messages);
  if(messagesKey!==lastMessages) {
    lastMessages=messagesKey; $('messages').replaceChildren();
    if(!state.messages.length) {
      const welcome=element('div',undefined,'welcome');
      welcome.append(element('div','b.','welcome-icon'),element('h3','Hello, how can we help?'),element('p','Tell us about your order. We can check its delivery or help with a refund.'),element('small','Start with an order on the left, or write a message below.'));
      $('messages').append(welcome);
    }
    for(const message of state.messages) {
      const row=element('div',undefined,'bubble-row '+message.role);
      row.append(element('span',message.role==='user'?'You':'Basket Lane','speaker'),element('div',message.content,'bubble'));
      $('messages').append(row);
    }
    $('messages').scrollTop=$('messages').scrollHeight;
  }
  $('send').disabled=state.busy||sending; $('reset').disabled=state.busy||sending;
  $('progress').textContent=state.pending?'Waiting for a staff decision. Use the refund approval card.':state.busy?'Working on your request…':'Ready when you are.';
  $('engine').textContent=state.engine==='auto'?'Automatic':state.engine;
  $('model-status').textContent=state.model_enabled?'Rules first · model fallback configured':'Rules only · model fallback off';
  $('trace').replaceChildren(...(state.trace.length?state.trace.map(name=>element('li',labels[name]||name)):[element('li',state.busy?'Request in progress…':'The steps taken will appear here.','placeholder')]));
  $('calls').replaceChildren(...(state.calls.length?state.calls.map(call=>{const row=element('div',undefined,'call');row.append(element('strong',call.tool),element('div',JSON.stringify(call.args)));return row;}):[element('span','No tools used yet.')]));
  const approvalKey=JSON.stringify(state.pending);
  if(approvalKey!==lastApproval) {
    lastApproval=approvalKey; $('approval').replaceChildren();
    if(!state.pending) $('approval').append(element('div','No refund waiting for approval.','empty-approval'));
    else {
      const pending=state.pending, card=element('div',undefined,'approval-card'), actions=element('div',undefined,'approval-actions');
      card.append(element('span',pending.order_id),element('strong',money(pending.amount)),element('p','Ownership and policy checked. Approve only if this matches the customer’s request.'));
      for(const [label,approved,style] of [['Approve',true,'primary'],['Reject',false,'secondary']]) {
        const button=element('button',label,style); button.onclick=async()=>{
          actions.querySelectorAll('button').forEach(b=>b.disabled=true);
          try{await api('/api/approval',{id:pending.id,approved});error('');await refresh();}
          catch(e){error(e.message); actions.querySelectorAll('button').forEach(b=>b.disabled=false);}
        }; actions.append(button);
      }
      card.append(actions,element('p','No decision within two minutes means rejection.')); $('approval').append(card);
      if(window.innerWidth<1150)card.scrollIntoView({behavior:'smooth',block:'center'});
    }
  }
}
async function refresh() {
  clearTimeout(timer);
  try {const initial=!state; state=await api('/api/session'); if(initial)renderOrders(); render();}
  catch(e){error('Cannot reach the local server. Make sure web.py is running.');}
  timer=setTimeout(refresh,state?.busy?600:3000);
}
$('chat-form').onsubmit=async event=>{
  event.preventDefault(); if(!state||state.busy||sending)return;
  const message=$('message').value.trim(); if(!message)return;
  sending=true; render(); error('');
  try{await api('/api/message',{message});$('message').value='';await refresh();}
  catch(e){error(e.message);} finally {sending=false;if(state)render();}
};
$('message').onkeydown=event=>{if(event.key==='Enter'&&!event.shiftKey&&!event.isComposing){event.preventDefault();$('chat-form').requestSubmit();}};
$('reset').onclick=async()=>{try{await api('/api/reset',{});error('');await refresh();}catch(e){error(e.message);}};
document.querySelectorAll('[data-prompt]').forEach(button=>button.onclick=()=>fill(button.dataset.prompt));
refresh();
