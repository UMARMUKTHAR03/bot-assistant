// Optional local pilot. No network or SDK initialization on import.
// The auth document suppresses referrers. On same-origin auth POSTs, Fetch §3.2
// can also turn Origin into "null" under that policy. Preserve the strict server
// Origin check, and expose at most the site root, never an action URL or QR ticket.
export const authPostReferrer = Object.freeze({referrerPolicy:"same-origin",referrer:"/"});
const controls = Object.freeze({ "Content-Type":"application/json", "X-Oxygen-Auth":"1" });
function validOrigin(expected, location) {
  if (typeof expected !== "string" || location?.origin !== expected) return false;
  try { const parsed = new URL(expected); return parsed.protocol === "https:" && parsed.origin === expected; }
  catch { return false; }
}
// Only stable categories reach the page; never show raw Firebase messages or server bodies.
const sessionFailure = code => Object.assign(new Error("Could not confirm the ChatTPG session."), {code});
export function showLoginFailure(status, error, method) {
  const code=error?.code;
  let message=method==="google" ? "Google sign-in was not completed. Try again or use your original sign-in method."
                                : "Could not sign in. Check your details and try again.";
  if (code==="auth/network-request-failed" || code==="oxygen/network")
    message="Could not reach the sign-in service. Check your connection before trying again.";
  else if (code==="auth/too-many-requests" || code==="oxygen/limited")
    message="Too many sign-in attempts. Wait before trying again.";
  else if (code==="oxygen/unavailable")
    message="ChatTPG could not open your workspace right now. Try again later.";
  else if (code==="oxygen/session")
    message="ChatTPG could not confirm your workspace session. Use your original sign-in method or contact support.";
  else if (code==="oxygen/redirect")
    message="Same-tab Google sign-in did not finish. You can use the Google popup instead.";
  else if (method==="google") {
    if (code==="auth/popup-closed-by-user" || code==="auth/cancelled-popup-request")
      message="The Google window closed before sign-in completed. You’re still on the ChatTPG login page.";
    if (code==="auth/popup-blocked" || code==="auth/operation-not-supported-in-this-environment" || code==="auth/web-storage-unsupported")
      message="This browser could not open Google sign-in. Open ChatTPG directly in Safari or Chrome and try there.";
  }
  status.textContent=message;
  // A phone keyboard or the provider buttons can leave the status above the visible area.
  status.scrollIntoView?.({block:"nearest",behavior:"instant"});
}
// UI-only clock: delivered mail and cooldown eligibility are not account-status signals.
export const RESET_WAIT_MS = 60_000;
export function showResetCooldown(button, until, {now=Date.now, later=setTimeout}={}) {
  const label=button.textContent;
  const render=()=>{
    const ms=Math.max(0, until-now());
    button.disabled=ms>0;
    button.textContent=ms>0 ? `Request again in ${Math.ceil(ms/1000)}s` : label;
    if(ms>0)later(render,Math.min(ms,1000));
  };
  render();
}
export function nativeFirebaseFlow({ enabled = false, expectedOrigin, auth, sdk, location, request, verificationMail=false, signupEnabled=false, googleEnabled=false, appleEnabled=false, phoneEnabled=false, getRedirectAuth=null, redirectProject="", getTabStorage=()=>window.sessionStorage, emailActionReturnEnabled=false }) {
  if (enabled !== true || !validOrigin(expectedOrigin, location) || !auth || !sdk || typeof request !== "function")
    return null;
  // This destination comes ONLY from the validated configured origin. Never
  // accept a caller-supplied return URL, copy query/hash, or mint a session here.
  const actionOptions=emailActionReturnEnabled===true
    ? [Object.freeze({url:expectedOrigin+"/auth/firebase/login",handleCodeInApp:false})] : [];
  const submit = async (path, payload) => {
    let res;
    try {
      res=await request(path,{method:"POST",mode:"same-origin",credentials:"same-origin",redirect:"error",...authPostReferrer,
        cache:"no-store",headers:controls,body:JSON.stringify(payload)});
    } catch { throw sessionFailure("oxygen/network"); }
    if (signupEnabled===true && path==="/auth/firebase/session" && res.status===422)return "invalid_setup";
    if (!res.ok && res.status!==409) throw sessionFailure(
      res.status===429 ? "oxygen/limited" : res.status>=500 ? "oxygen/unavailable" : "oxygen/session");
    let body;
    try { body=await res.json(); } catch { throw sessionFailure("oxygen/session"); }
    if (signupEnabled===true && path==="/auth/firebase/session" && res.status===409 && body?.next==="onboarding")return "setup";
    if (!res.ok || body?.ok!==true) throw sessionFailure("oxygen/session");
  };
  let busy = false, waiting = null, timer = null, setupToken=null,setupTimer=null, resetAfter=0;
  const clearSetup=()=>{setupToken=null;clearTimeout(setupTimer);setupTimer=null;};
  const maxWait = 240000;
  let phoneChallenge=null,phoneNumber=null,phoneUntil=0,phoneAttempts=0,phoneAfter=0,phoneTimer=null;
  const clearPhone=()=>{phoneChallenge=phoneNumber=null;phoneUntil=phoneAttempts=0;clearTimeout(phoneTimer);phoneTimer=null;};
  const stopWaiting = async () => {
    const old = waiting; waiting = null; clearTimeout(timer); timer = null;
    if (old && auth.currentUser === old.user) await sdk.signOut(auth);
  };
  const usable = current => current && waiting === current && auth.currentUser === current.user && Date.now() < current.until;
  const getToken = async (user,provider="password") => {
    const result = await sdk.getIdTokenResult(user, true);
    if (result?.signInProvider !== provider || typeof result?.token !== "string" ||
        !result.token.length || result.token.length > 8192) throw new Error("Email sign-in is unavailable.");
    return result.token;
  };
  const signedIn=()=>{
    // This is a fixed UI mode, never a ticket or caller-provided return URL.
    if(location.pathname==="/auth/firebase/login" && ["#qr-phone","#qr-phone-signup"].includes(location.hash))
      return "signed_in_for_qr";
    location.replace("/");return "signed_in";
  };
  const exchangeToken = async token => {
    const result=await submit("/auth/firebase/session", {idToken:token});
    if(result==="invalid_setup")throw sessionFailure("oxygen/session");
    if(result==="setup"){setupToken=token;setupTimer=setTimeout(clearSetup,maxWait);return "onboarding_required";}
    return signedIn();
  };
  const run = async fn => {
    if (busy) throw new Error("Another account request is in progress.");
    busy = true;
    try { return await fn(); } finally { busy = false; }
  };
  // This tab marker is a UI hint, never proof of identity. Only the SDK result
  // and existing server exchange can authorize the workspace.
  const redirectKey="oxygen.google.redirect.v1."+redirectProject, redirectTTL=10*60*1000;
  const hasRedirect=()=>{try{return getTabStorage().getItem(redirectKey)!==null;}catch{return false;}};
  const forgetRedirect=()=>{try{getTabStorage().removeItem(redirectKey);}catch{}};
  const redirectMethods=signupEnabled===true && googleEnabled===true && typeof getRedirectAuth==="function" ? {
    hasGoogleRedirect:hasRedirect,
    startGoogleRedirect:()=>run(async()=>{
      if(location.pathname!=="/auth/firebase/login" || location.search ||
          !["","#signup","#qr-phone","#qr-phone-signup"].includes(location.hash)) throw sessionFailure("oxygen/redirect");
      const startHash=location.hash;
      await stopWaiting();clearSetup();clearPhone();
      if(location.hash!==startHash||location.search||location.pathname!=="/auth/firebase/login")
        throw sessionFailure("oxygen/redirect");
      try {
        const tab=getTabStorage();
        const timestamp=String(Date.now());tab.setItem(redirectKey,timestamp);
        if(tab.getItem(redirectKey)!==timestamp)throw sessionFailure("oxygen/redirect");
        const provider=new sdk.GoogleAuthProvider();provider.setCustomParameters({prompt:"select_account"});
        await sdk.signInWithRedirect(getRedirectAuth(),provider);
      } catch(error){forgetRedirect();if(error?.code)throw error;throw sessionFailure("oxygen/redirect");}
    }),
    finishGoogleRedirect:()=>run(async()=>{
      if(!hasRedirect())return "no_redirect";
      let stamp;
      try {stamp=Number(getTabStorage().getItem(redirectKey));getTabStorage().removeItem(redirectKey);}
      catch {throw sessionFailure("oxygen/redirect");}
      const age=Date.now()-stamp;
      if(!Number.isSafeInteger(stamp)||age<0||age>redirectTTL||location.pathname!=="/auth/firebase/login"||
          location.search||!["","#signup","#qr-phone","#qr-phone-signup"].includes(location.hash))throw sessionFailure("oxygen/redirect");
      const returnHash=location.hash;
      const other=getRedirectAuth();let token;
      try{
        // Do not use currentUser, callback parameters, or a stored token as a substitute.
        const result=await sdk.getRedirectResult(other);
        if(result?.operationType!=="signIn"||result.providerId!=="google.com"||!result.user)throw sessionFailure("oxygen/redirect");
        await sdk.reload(result.user);
        if(result.user.emailVerified!==true)throw sessionFailure("oxygen/redirect");
        token=await getToken(result.user,"google.com");
      }finally{await sdk.signOut(other);}
      if(location.hash!==returnHash||location.search||location.pathname!=="/auth/firebase/login")
        throw sessionFailure("oxygen/redirect");
      return exchangeToken(token);
    })
  }:{};
  return Object.freeze({
    ...redirectMethods,
    login: (email, password, watch=false) => run(async () => {
      await stopWaiting();clearSetup();clearPhone();
      let token, keep=false;
      try {
        const {user} = await sdk.signInWithEmailAndPassword(auth,email,password);
        await sdk.reload(user);
        if (user.emailVerified !== true) {
          if (watch === true && auth.currentUser === user) {
            waiting = {user,until:Date.now()+maxWait};keep=true;
            timer = setTimeout(() => {void stopWaiting().catch(()=>{});},maxWait);
            return "verification_pending";
          }
          return "verification_required";
        }
        token=await getToken(user);
      } finally { if(!keep) await sdk.signOut(auth); }
      return exchangeToken(token);
    }),
    ...(signupEnabled===true&&googleEnabled===true?{
      googleLogin:()=>run(async()=>{
        // On a normal tap, call the popup SDK before yielding the activation event.
        if(waiting)await stopWaiting();
        clearSetup();clearPhone();
        let token;
        try{
          const provider=new sdk.GoogleAuthProvider();
          provider.setCustomParameters({prompt:"select_account"});
          const {user}=await sdk.signInWithPopup(auth,provider);
          await sdk.reload(user);
          if(user.emailVerified!==true)throw Error("Google account not verified.");
          token=await getToken(user,"google.com");
        }finally{await sdk.signOut(auth);}
        return exchangeToken(token);
      })
    }:{}),
    ...(signupEnabled===true&&appleEnabled===true?{
      appleLogin:()=>run(async()=>{
        await stopWaiting();clearSetup();clearPhone();
        let token;
        try{
          const provider=new sdk.OAuthProvider("apple.com");
          provider.addScope("email");
          provider.addScope("name");
          const {user}=await sdk.signInWithPopup(auth,provider);
          await sdk.reload(user);
          if(user.emailVerified!==true)throw Error("Apple account not verified.");
          token=await getToken(user,"apple.com");
        }finally{await sdk.signOut(auth);}
        return exchangeToken(token);
      })
    }:{}),
    ...(signupEnabled===true&&phoneEnabled===true?{
      requestPhoneCode:(number,container)=>run(async()=>{
        if(typeof number!=="string"||!/^\+[1-9][0-9]{7,14}$/.test(number))return "phone_invalid";
        if(Date.now()<phoneAfter)return "phone_cooldown";
        await stopWaiting();clearSetup();clearPhone();
        phoneAfter=Date.now()+60000;
        let verifier;
        try{
          verifier=new sdk.RecaptchaVerifier(auth,container,{size:"normal"});
          phoneChallenge=await sdk.signInWithPhoneNumber(auth,number,verifier);
          phoneNumber=number;phoneUntil=Date.now()+maxWait;phoneTimer=setTimeout(clearPhone,maxWait);
          return "phone_code_requested";
        }catch{clearPhone();return "phone_request_unknown";}
        finally{verifier?.clear();}
      }),
      confirmPhoneCode:(code)=>run(async()=>{
        if(!phoneChallenge||Date.now()>=phoneUntil){clearPhone();return "phone_expired";}
        if(typeof code!=="string"||!/^\d{6}$/.test(code))return "phone_code_invalid";
        phoneAttempts++;
        let token;
        try{
          const {user}=await phoneChallenge.confirm(code);
          if(user.phoneNumber!==phoneNumber)throw Error("Phone mismatch");
          await sdk.reload(user);
          if(user.phoneNumber!==phoneNumber)throw Error("Phone mismatch");
          token=await getToken(user,"phone");clearPhone();
        }catch(error){
          if(error?.code==="auth/invalid-verification-code"&&phoneAttempts<3)return "phone_code_invalid";
          clearPhone();return "phone_expired";
        }finally{await sdk.signOut(auth);}
        return exchangeToken(token);
      }),
      cancelPhone:clearPhone
    }:{}),
    ...(signupEnabled===true?{
      signup:(email,password)=>run(async()=>{
        await stopWaiting();clearSetup();clearPhone();let keep=false;
        try{
          const {user}=await sdk.createUserWithEmailAndPassword(auth,email,password);
          await sdk.reload(user);
          if(user.emailVerified!==true&&auth.currentUser===user){
            waiting={user,until:Date.now()+maxWait};keep=true;
            timer=setTimeout(()=>{void stopWaiting().catch(()=>{});},maxWait);
            return "verification_pending";
          }
          // A newly registered user never bypasses fresh verified-token exchange.
          if(user.emailVerified!==true)return "verification_required";
          const token=await getToken(user);await sdk.signOut(auth);
          return exchangeToken(token);
        }finally{if(!keep && auth.currentUser)await sdk.signOut(auth);}
      }),
      sendDefaultVerification:()=>run(async()=>{
        const current=waiting;
        if(!usable(current))return "sign_in_again";
        await sdk.reload(current.user);
        if(!usable(current))return "sign_in_again";
        if(current.user.emailVerified===true)return "already_verified";
        try{await sdk.sendEmailVerification(current.user,...actionOptions);return "mail_accepted";}
        catch{return "mail_unknown";}
      }),
      finishOnboarding:(values)=>run(async()=>{
        if(!setupToken)return "sign_in_again";
        const result=await submit("/auth/firebase/session",{idToken:setupToken,onboarding:values});
        if(result==="invalid_setup")return result;
        if(result==="setup")throw Error("Could not confirm your profile.");
        clearSetup();return signedIn();
      }),
      resetPassword:(email)=>run(async()=>{
        // Firebase's own reset action handler and expiry are deliberately unchanged.
        if(typeof email!=="string"||!email.trim()||email.length>254)return "reset_unavailable";
        if(Date.now()<resetAfter)return "reset_reported";
        resetAfter=Date.now()+RESET_WAIT_MS;
        await stopWaiting();clearSetup();clearPhone();
        try{await sdk.sendPasswordResetEmail(auth,email.trim(),...actionOptions);}catch{/* No account-specific response. */}
        return "reset_reported";
      }),
      cancelOnboarding:clearSetup
    }:{}),
    checkVerification: () => run(async () => {
      const current=waiting;
      if(!usable(current)){await stopWaiting();return "sign_in_again";}
      try{
        await sdk.reload(current.user);
        if(!usable(current)){await stopWaiting();return "sign_in_again";}
        if(current.user.emailVerified!==true)return "verification_pending";
        const token=await getToken(current.user);
        if(!usable(current)){await stopWaiting();return "sign_in_again";}
        await stopWaiting();
        // The server still verifies a fresh signed provider token and exact prelinked identity.
        if(Date.now()>=current.until)return "sign_in_again";
        return exchangeToken(token);
      }catch(error){await stopWaiting();throw error;}
    }),
    ...(verificationMail===true?{
      sendVerificationEmail:()=>run(async()=>{
        const current=waiting;
        if(!usable(current)){await stopWaiting();return "sign_in_again";}
        let token;
        try{
          await sdk.reload(current.user);
          if(!usable(current)){await stopWaiting();return "sign_in_again";}
          if(current.user.emailVerified===true)return "already_verified";
          token=await getToken(current.user);
          if(!usable(current)){await stopWaiting();return "sign_in_again";}
        }catch{return "verification_check_failed";}
        // A single explicit click; no automatic resend and no persisted token.
        try{
          const response=await request("/auth/firebase/verification-email",{
            method:"POST",mode:"same-origin",credentials:"same-origin",redirect:"error",...authPostReferrer,
            cache:"no-store",headers:controls,body:JSON.stringify({idToken:token})
          });
          if(response.status===429)return "mail_cooldown";
          if([401,403,404].includes(response.status))return "mail_unavailable";
          if(response.ok&&(await response.json())?.ok===true)return "mail_accepted";
          return "mail_unknown";
        }catch{return "mail_unknown";}
      })
    }:{}),
    cancelVerification: () => stopWaiting(),
    logout: () => run(async () => {
      // Never redirect on a failed native logout; the user can retry from the current page.
      await stopWaiting();clearSetup();clearPhone();
      let clientCleared = true;
      try { await sdk.signOut(auth); } catch { clientCleared = false; }
      await submit("/auth/logout", {});
      if (!clientCleared) throw new Error("Could not confirm browser sign-out. Try again.");
      location.replace("/");
      return "signed_out";
    })
  });
}

// Reuse an existing sign-in form; do not create a registration page or add another provider.
export function mountNativeFirebaseForm({form,email,password,submit,status,flow,signupMode=false}) {
  if (!flow || !form || !email || !password || !submit || !status) return false;
  status.setAttribute("role","status");
  let pending = false;
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (pending || form.getAttribute("aria-busy")==="true") return;
    const address = email.value.trim(), secret = password.value;
    if (!address || address.length > 254 || !secret || secret.length > 256 || email.validity?.valid === false) {
      status.textContent = "Check your email address and password.";
      return;
    }
    pending = true; submit.disabled = true; form.setAttribute("aria-busy","true");
    status.textContent = signupMode ? "Creating your account…" : "Signing in…";
    try {
      const outcome = signupMode===true && typeof flow.signup==="function" ? await flow.signup(address,secret) : await flow.login(address,secret,true);
      if (outcome === "signed_in_for_qr")form.dispatchEvent(new Event("oxygen:qr-phone-ready"));
      if (outcome === "onboarding_required")form.dispatchEvent(new Event("oxygen:setup"));
      if (outcome === "verification_pending") form.dispatchEvent(new Event(signupMode ? "oxygen:signup-verification-pending" : "oxygen:verification-pending"));
      if (outcome === "verification_required") status.textContent = "Verify your email, then try signing in again.";
    } catch (error) {
      if(signupMode)status.textContent="Could not create your account. Check your details or sign in if you already have an account.";
      else showLoginFailure(status,error,"email");
    } finally {
      password.value = ""; pending = false; submit.disabled = false; form.removeAttribute("aria-busy");
    }
  });
  return true;
}
