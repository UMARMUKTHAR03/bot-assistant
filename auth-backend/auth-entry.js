/* Only delivered by the private same-origin Oxygen development server. */
(() => {
  'use strict';
  const q=s=>document.querySelector(s),form=q('form'),name=form.elements.name,email=form.elements.email,pass=form.elements.password;
  const signup=location.pathname.endsWith('/signup');
  q('h1').textContent=signup?'Create an Oxygen account':'Log in to Oxygen';
  document.title=q('h1').textContent;
  q('#tag').textContent='Private local preview. Use a disposable .test email and a new test password. No verification email is sent. The account is erased when this preview server stops.';
  q('#person').hidden=!signup;name.required=signup;name.disabled=!signup;
  q('[type=submit]').textContent=signup?'Create account':'Log in';
  email.placeholder='name@example.test';email.autocomplete='off';
  email.setAttribute('pattern','[^@ ]+@[^@ ]+\\.test');
  pass.autocomplete=signup?'new-password':'current-password';
  q('footer span').textContent=signup?'Already have an Oxygen account?':'New to Oxygen?';
  const toggle=q('#switch');toggle.textContent=signup?'Log in':'Create account';
  toggle.onclick=()=>location.replace(signup?'/oxygen-account/login':'/oxygen-account/signup');
  const back=document.createElement('a');back.href='/before-login/';back.textContent='Back to Oxygen';q('footer').after(back);
  back.onclick=e=>{if(document.referrer.startsWith(location.origin+'/before-login/')){e.preventDefault();history.back();}};
  const reveal=q('#reveal');reveal.onclick=()=>{
   const previouslyHidden=pass.type==='password';pass.type=previouslyHidden?'text':'password';
   reveal.textContent=previouslyHidden?'Hide':'Show';reveal.setAttribute('aria-pressed',String(previouslyHidden));reveal.setAttribute('aria-label',previouslyHidden?'Hide password':'Show password');};
  reveal.textContent='Show';reveal.setAttribute('aria-label','Show password');
  const err=q('[role=alert]'),submit=q('[type=submit]');
  form.addEventListener('submit',async e=>{
    e.preventDefault();if(submit.disabled||!form.reportValidity())return;
    if(!email.value.trim().toLowerCase().endsWith('.test')){err.textContent='Use a disposable .test email address.';return;}
    submit.disabled=toggle.disabled=true;err.textContent='';
    try{
      const body={email:email.value.trim(),password:pass.value};if(signup)body.name=name.value.trim();
      const r=await fetch(signup?'/auth/register':'/auth/login',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
      const data=await r.json();
      if(r.ok&&data.ok){pass.value='';location.replace('/');return;}
      err.textContent=data.error||'Oxygen could not sign you in.';pass.focus();
    }catch{err.textContent='The private Oxygen server is unavailable; no sign-in was confirmed.';}
    finally{submit.disabled=toggle.disabled=false;}
  });
})();