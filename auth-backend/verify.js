'use strict';
const form=document.querySelector('form'), statusBox=document.querySelector('[role=status]'), button=form.querySelector('button');
const finish=location.pathname.endsWith('/finish'),ticket=location.hash.slice(1);
if(finish){history.replaceState(null,'',location.pathname);document.querySelector('h1').textContent='Finish creating your Oxygen account';form.querySelector('fieldset').hidden=false;form.querySelector('fieldset').disabled=false;button.textContent='Verify and create account';}
form.addEventListener('submit',async ev=>{
 ev.preventDefault(); if(button.disabled||!form.reportValidity())return; button.disabled=true;
 try {
  const data=Object.fromEntries(new FormData(form)); if(finish)data.ticket=ticket;
  const resp=await fetch(finish?'/auth/register':'/oxygen-account/request',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
  const json=await resp.json();
  if(!resp.ok){statusBox.textContent=json.error||'Could not verify.';return;}
  if(finish){form.reset();location.replace('/');}else{statusBox.textContent='Check the local test mailbox for your Oxygen verification link.';}
 } catch{statusBox.textContent='The private Oxygen server is unavailable.';}finally{button.disabled=false;}
});