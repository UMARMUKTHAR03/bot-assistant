import {createOxygenFirebaseBridge} from "/auth/firebase/bridge.mjs";
import {mountNativeFirebaseForm} from "/auth/firebase/flow.mjs";
const form=document.querySelector("form"), status=document.querySelector("#status");
try {
  const response=await fetch("/auth/firebase/config",{credentials:"same-origin",cache:"no-store",redirect:"error"});
  if (!response.ok) throw new Error("Configuration unavailable");
  const config=await response.json(), flow=createOxygenFirebaseBridge(config);
  if (!mountNativeFirebaseForm({form,email:form.elements.email,password:form.elements.password,
       submit:form.querySelector("button"),status,flow})) throw new Error("Sign-in disabled");
  form.hidden=false;status.textContent="";
} catch { status.textContent="Oxygen sign-in is unavailable right now."; }
