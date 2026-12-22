// Optional local pilot. No network or SDK initialization on import.
const controls = Object.freeze({ "Content-Type":"application/json", "X-Oxygen-Auth":"1" });
function validOrigin(expected, location) {
  if (typeof expected !== "string" || location?.origin !== expected) return false;
  try { const parsed = new URL(expected); return parsed.protocol === "https:" && parsed.origin === expected; }
  catch { return false; }
}
export function nativeFirebaseFlow({ enabled = false, expectedOrigin, auth, sdk, location, request, verificationMail=false, signupEnabled=false, googleEnabled=false, appleEnabled=false, phoneEnabled=false }) {
  if (enabled !== true || !validOrigin(expectedOrigin, location) || !auth || !sdk || typeof request !== "function")
    return null;
  const submit = async (path, payload) => {
    const res = await request(path, {
      method:"POST", mode:"same-origin", credentials:"same-origin", redirect:"error",
      cache:"no-store", headers:controls, body:JSON.stringify(payload)
    });
    if (signupEnabled===true && path==="/auth/firebase/session" && res.status===409 && (await res.json())?.next==="onboarding")return "setup";
    if (signupEnabled===true && path==="/auth/firebase/session" && res.status===422)return "invalid_setup";
    if (!res.ok || (await res.json())?.ok !== true) throw new Error("Could not confirm the Oxygen session.");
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
  const exchangeToken = async token => {
    const result=await submit("/auth/firebase/session", {idToken:token});
    if(result==="setup"){setupToken=token;setupTimer=setTimeout(clearSetup,maxWait);return "onboarding_required";}
    location.replace("/");
    return "signed_in";
  };
  const run = async fn => {
    if (busy) throw new Error("Another account request is in progress.");
    busy = true;
    try { return await fn(); } finally { busy = false; }
  };
  return Object.freeze({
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
        await stopWaiting();clearSetup();clearPhone();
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
        try{await sdk.sendEmailVerification(current.user);return "mail_accepted";}
        catch{return "mail_unknown";}
      }),
      finishOnboarding:(values)=>run(async()=>{
        if(!setupToken)return "sign_in_again";
        const result=await submit("/auth/firebase/session",{idToken:setupToken,onboarding:values});
        if(result==="invalid_setup")return result;
        if(result==="setup")throw Error("Could not confirm your profile.");
        clearSetup();location.replace("/");return "signed_in";
      }),
      resetPassword:(email)=>run(async()=>{
        // Firebase's own reset action handler and expiry are deliberately unchanged.
        if(typeof email!=="string"||!email.trim()||email.length>254)return "reset_unavailable";
        if(Date.now()<resetAfter)return "reset_reported";
        resetAfter=Date.now()+60000;
        await stopWaiting();clearSetup();clearPhone();
        try{await sdk.sendPasswordResetEmail(auth,email.trim());}catch{/* No account-specific response. */}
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
            method:"POST",mode:"same-origin",credentials:"same-origin",redirect:"error",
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
    if (pending) return;
    const address = email.value.trim(), secret = password.value;
    if (!address || address.length > 254 || !secret || secret.length > 256 || email.validity?.valid === false) {
      status.textContent = "Check your email address and password.";
      return;
    }
    pending = true; submit.disabled = true; form.setAttribute("aria-busy","true");
    status.textContent = "Signing in…";
    try {
      const outcome = signupMode===true && typeof flow.signup==="function" ? await flow.signup(address,secret) : await flow.login(address,secret,form.querySelector("#watch-verification")?.checked===true);
      if (outcome === "onboarding_required")form.dispatchEvent(new Event("oxygen:setup"));
      if (outcome === "verification_pending") form.dispatchEvent(new Event("oxygen:verification-pending"));
      if (outcome === "verification_required") status.textContent = "Verify your email, then try signing in again.";
    } catch {
      status.textContent = "Could not sign in. Check your details and try again.";
    } finally {
      password.value = ""; pending = false; submit.disabled = false; form.removeAttribute("aria-busy");
    }
  });
  return true;
}
