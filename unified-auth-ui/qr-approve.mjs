const el=id=>document.getElementById(id);
const ticket=location.hash.slice(1);
history.replaceState(null,"",location.pathname);
const valid=/^[A-Za-z0-9_-]{32}$/.test(ticket);
const state=el("qr-status"),panel=el("qr-grant-panel"),login=el("qr-direct-login");
let busy=false,ended=!valid,approval=null;
const request=(op,data)=>fetch("/auth/qr/"+op,{method:"POST",mode:"same-origin",credentials:"same-origin",redirect:"error",cache:"no-store",headers:{"Content-Type":"application/json","X-Oxygen-Auth":"1"},body:JSON.stringify(data)});
const check=async()=>{
  if(ended||busy)return;busy=true;panel.hidden=true;login.hidden=true;approval=null;
  try{
    const r=await request("status",{ticket});
    if(!r.ok)throw Error();
    const data=await r.json();approval=data.approval;el("qr-account").textContent=data.name;
    state.textContent="Check the desktop comparison code and confirm only if you started this request.";panel.hidden=false;
  }catch{state.textContent="Sign in directly with Email or Google (if enabled), complete any first-time setup, then return to this tab and check your account. If this tab closes or the QR expires, rescan.";login.hidden=false;}
  finally{busy=false;}
};
el("qr-check").addEventListener("click",check);
window.addEventListener("focus",()=>{if(!login.hidden&&!ended)void check();});
el("qr-approve").addEventListener("click",async()=>{
  if(ended||busy||panel.hidden||!approval)return;
  const code=el("qr-compare").value;
  if(!/^\d{8}$/.test(code)||!el("qr-consent").checked){state.textContent="Enter the comparison code and confirm this is your own request.";return;}
  busy=true;el("qr-approve").disabled=true;
  try{
    const r=await request("grant",{ticket,code,confirmed:true,approval});
    if(!r.ok)throw Error();
    ended=true;panel.hidden=true;state.textContent="Approval received. Return to your desktop.";
  }catch{state.textContent="Approval was not completed. Check the code or restart QR sign-in.";}
  finally{el("qr-compare").value="";el("qr-consent").checked=false;el("qr-approve").disabled=false;busy=false;}
});
el("qr-deny").addEventListener("click",()=>{if(!busy){ended=true;panel.hidden=true;state.textContent="Not approved. Cancel the request on the desktop.";}});
if(!valid)state.textContent="This QR sign-in link is invalid or expired.";else void check();
