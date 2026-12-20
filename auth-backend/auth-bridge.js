/* Oxygen private email-auth bridge; never submits credentials on the guest page. */
(() => {
  'use strict';
  const d=document.querySelector('#demo-auth'); if(!d||d.dataset.oxygenBridge)return;
  d.dataset.oxygenBridge='on';
  const choices=d.querySelector('#demo-auth-choice'),step=d.querySelector('#demo-auth-step');
  if(!choices||!step)return;
  const n=(tag,text)=>{const e=document.createElement(tag);if(text)e.textContent=text;return e;};
  const area=n('div');area.id='oxygen-auth-routes'; area.className='demo-auth-choice';
  const providers=n('div');providers.className='demo-methods';providers.setAttribute('aria-label','Unavailable sign-in methods');
  for(const provider of ['Google','Apple','phone','QR code']){
    const b=n('button',provider+' · Not configured');b.type='button';b.disabled=true;b.className='demo-method';providers.append(b);
  }
  const login=n('a','Log in to Oxygen'),signup=n('a','Create an Oxygen account');
  login.className='pill primary';signup.className='pill';login.id='oxygen-login-link';signup.id='oxygen-signup-link';
  const status=n('p','Email sign-in needs the private Oxygen server. No account information is collected on this page.');status.setAttribute('role','status');
  const actions=n('div');actions.className='demo-methods';actions.hidden=true;actions.append(login,signup);
  area.append(actions,status,providers);step.after(area);
  const badge=d.querySelector('.demo-auth-badge');if(badge)badge.textContent='Oxygen account';
  const copy=d.querySelector('#demo-auth-copy'),title=d.querySelector('#demo-auth-title');
  function fix(){
    if(!d.open)return;
    choices.style.display='none';step.style.display='none';
    if(title&&title.textContent!=='Log in or sign up')title.textContent='Log in or sign up';
    const message='Use an Oxygen account, not a ChatGPT or provider password.';
    if(copy&&copy.textContent!==message)copy.textContent=message;
  }
  new MutationObserver(fix).observe(d,{attributes:true,attributeFilter:['open'],subtree:true,childList:true});fix();
  if(!['127.0.0.1','localhost','[::1]'].includes(location.hostname))return;
  if(document.currentScript?.dataset?.oxygenLocalAuth==='v1'){
    login.href='/oxygen-account/login';signup.href='/oxygen-account/signup';actions.hidden=false;
    status.textContent='Private Oxygen test account. Verification goes to a local test mailbox only. Use a disposable .test address and a new test password. External sign-in is not configured.';
  }
})();