import {authPostReferrer} from "/auth/firebase/flow.mjs";
// The synchronous shared appearance script normally handles this before CSS.
if(!window.chatTPGAppearance)try {
  const theme=localStorage.getItem("oxygen-preview-theme");
  if(["light","dark","black","system"].includes(theme))document.documentElement.dataset.authTheme=theme;
} catch {}
const el=id=>document.getElementById(id);
// Keep the ticket only in this document's memory, not in a login URL, storage, or an opener.
const ticket=location.hash.slice(1);
history.replaceState(null,"",location.pathname);
const valid=/^[A-Za-z0-9_-]{32}$/.test(ticket);
const state=el("qr-status"),panel=el("qr-grant-panel"),signin=el("qr-signin-step"),again=el("qr-check");
const account=el("qr-account"),hint=el("qr-account-hint"),code=el("qr-compare"),consent=el("qr-consent"),approve=el("qr-approve");
let busy=false,ended=false,approval=null,expiryTimer=null,hiddenSince=false,loginOpened=false;
el("qr-direct-login").addEventListener("click",()=>{loginOpened=true;});
const request=(op,data)=>fetch("/auth/qr/"+op,{method:"POST",mode:"same-origin",credentials:"same-origin",redirect:"error",...authPostReferrer,cache:"no-store",headers:{"Content-Type":"application/json","X-Oxygen-Auth":"1"},body:JSON.stringify(data)});
const resetConsent=()=>{code.value="";consent.checked=false;approve.disabled=true;};
const update=()=>{approve.disabled=busy||ended||!approval||!/^\d{8}$/.test(code.value)||!consent.checked;};
code.addEventListener("input",update);consent.addEventListener("change",update);
const forget=()=>{clearTimeout(expiryTimer);approval=null;resetConsent();account.textContent=hint.textContent="";};
const finish=message=>{ended=true;forget();panel.hidden=signin.hidden=again.hidden=true;el("qr-return").hidden=false;state.textContent=message;};
const expired=()=>finish("This QR request ended or expired. Stay signed in on this phone. On your laptop choose Get a new QR code, then scan that code.");
const check=async()=>{
  if(ended||busy)return;
  busy=true;forget();panel.hidden=signin.hidden=again.hidden=true;
  try{
    const response=await request("status",{ticket});
    if(response.status===410){expired();return;}
    if(response.status===401){signin.hidden=again.hidden=false;state.textContent=loginOpened
        ? "This tab still can’t see a signed-in account. Finish sign-in in the other tab. If you already did, sign in directly in Safari or Chrome, then open a fresh laptop QR in that same browser."
        : "Sign in on this phone first. Scanning does not approve a laptop.";return;}
    if(!response.ok)throw Error();
    const data=await response.json();
    if(typeof data.approval!=="string"||!Number.isInteger(data.expiresIn)||data.expiresIn<0||data.expiresIn>120)throw Error();
    if(!data.expiresIn){expired();return;}
    approval=data.approval;account.textContent=data.name;hint.textContent=data.accountHint||"";
    state.textContent="You’re signed in on this phone. Check which account the laptop will open.";panel.hidden=false;
    expiryTimer=setTimeout(()=>{if(!busy&&!ended)expired();},data.expiresIn*1000);
  }catch{state.textContent="Could not check this QR request. Check your connection, then choose Check signed-in account.";again.hidden=false;}
  finally{busy=false;update();}
};
again.addEventListener("click",check);
document.addEventListener("visibilitychange",()=>{
  if(document.hidden){hiddenSince=true;return;}
  if(hiddenSince){hiddenSince=false;void check();}
});
// Some mobile tab switchers deliver focus but no visibility event.
window.addEventListener("focus",()=>{if(!signin.hidden&&!ended)void check();});
approve.addEventListener("click",async()=>{
  if(ended||busy||panel.hidden||!approval||!/^\d{8}$/.test(code.value)||!consent.checked)return;
  busy=true;approve.disabled=true;
  try{
    const response=await request("grant",{ticket,code:code.value,confirmed:true,approval});
    if(!response.ok)throw Error();
    finish("Approved. Look at your laptop to see whether the workspace opens.");
  }catch{
    forget();panel.hidden=true;again.hidden=false;
    state.textContent="Approval was not confirmed. Check the signed-in account again, then enter the current laptop code.";
  }finally{busy=false;update();}
});
el("qr-deny").addEventListener("click",async()=>{
  if(ended||busy||panel.hidden||!approval)return;
  busy=true;approve.disabled=true;
  try{
    const response=await request("decline",{ticket,approval});
    if(!response.ok)throw Error();
    finish("Not approved. This laptop request was cancelled.");
  }catch{forget();panel.hidden=true;again.hidden=false;state.textContent="Could not confirm cancellation. Cancel the request on your laptop.";}
  finally{busy=false;update();}
});
window.addEventListener("pagehide",()=>{forget();panel.hidden=true;});
window.addEventListener("pageshow",event=>{if(event.persisted)void check();});
if(!valid)expired();else void check();
