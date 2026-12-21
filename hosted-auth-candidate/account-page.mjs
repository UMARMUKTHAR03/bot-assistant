import {createStagingEmailFlow} from "./firebase.js";
import {accountNavigation} from "./navigation.js";
const form=document.querySelector("form"),title=document.querySelector("h1"),status=document.querySelector("#status");
const submit=form.querySelector('[type=submit]'),actions=document.querySelector("#actions");
const mode=location.pathname.split("/").pop(),nav=accountNavigation(fetch.bind(window),location.origin);
let flow, phase=mode==="finish"?"inspect":"email", busy=false, address="";
const labels=[["email","email-row"],["password","pass-row"],["displayName","name-row"],["birthday","dob-row"]];
function show(keys){for(const [k,id] of labels){const on=keys.includes(k);document.getElementById(id).hidden=!on;form.elements[k].disabled=!on;form.elements[k].required=on;}form.hidden=false;}
function ready(s){status.textContent=s;}
function button(label,run){const b=document.createElement("button");b.type="button";b.textContent=label;b.onclick=run;actions.replaceChildren(b);}
function exit(){location.replace("/oxygen-account/workspace/");}
function choose(result){if(result.screen==="login"){location.replace("/oxygen-account/login");return;}
 if(result.screen==="workspace"){exit();return;}
 if(result.screen==="all_set"){form.hidden=true;title.textContent="You’re all set";ready("");button("Continue",()=>chooseAfterSetup());return;}
 phase="name";title.textContent="Let’s confirm your age";show(["displayName","birthday"]);ready("Your birthday is checked here and isn’t saved to your profile.");
}
async function chooseAfterSetup(){try{choose(await nav.resume());}catch{ready("Your account could not be confirmed. Please try again.");}}
form.addEventListener("submit",async e=>{e.preventDefault();if(busy||!form.reportValidity())return;
 busy=true;submit.disabled=true;actions.replaceChildren();
 try{
  if(phase==="name"){const res=await nav.completeFirstTime(form.elements.displayName.value,form.elements.birthday.value);form.elements.birthday.value="";choose(res);return;}
  if(phase==="email"){address=form.elements.email.value.trim();
   if(mode==="reset"){await flow.reset(address);form.hidden=true;ready("If this address is registered, check your email for reset instructions.");return;}
   phase="password";title.textContent=mode==="signup"?"Create your password":"Enter your password";form.elements.password.autocomplete=mode==="signup"?"new-password":"current-password";show(["password"]);ready(address);form.elements.password.focus();return;}
  const result=await flow[mode](address,form.elements.password.value);
  if(result==="authenticated"){form.elements.password.value="";choose(await nav.resume());return;}
  if(result==="check_email"){form.elements.password.value="";form.hidden=true;ready("Check your email to verify the account, then log in.");return;}
  if(result==="verification_required"){ready("Verify your email before logging in.");button("Resend verification email",async()=>{
   if(busy||!form.reportValidity())return;busy=true;try{await flow.resendVerification(address,form.elements.password.value);ready("Check your email, then log in.");}
   catch{ready("Could not send the email. Please try again.");}finally{form.elements.password.value="";busy=false;}});}
 }catch{ready("Could not complete this request. Check your details and try again.");}
 finally{busy=false;submit.disabled=false;}
});
try{
 const r=await fetch("/oxygen-account/config",{credentials:"same-origin",cache:"no-store",redirect:"error"});
 if(!r.ok)throw Error();flow=createStagingEmailFlow(await r.json());
 if(mode==="logout"){
  title.textContent="Log out of Oxygen?";ready("You can cancel to stay signed in.");form.hidden=true;
  button("Log out",async()=>{if(busy)return;busy=true;ready("Logging out…");
   try{await flow.logout();location.replace(document.querySelector("#account-back").href);}catch{ready("Could not confirm logout. Please try again.");}finally{busy=false;}});
  const cancel=document.createElement("a");cancel.textContent="Cancel";cancel.href="/oxygen-account/workspace/";actions.append(" ",cancel);
 }
 else if(mode==="finish")await chooseAfterSetup();
 else {title.textContent={signup:"Create an Oxygen account",login:"Log in to Oxygen",reset:"Reset your password"}[mode];show(["email"]);ready("");}
}catch{form.hidden=true;ready("Hosted sign-in is unavailable. Return to Oxygen to use the signed-out preview.");}
