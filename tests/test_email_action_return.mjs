import test from "node:test";
import assert from "node:assert/strict";
import {nativeFirebaseFlow, showResetCooldown, RESET_WAIT_MS} from "../guest/unified-auth-ui/native-firebase-flow.mjs";

const origin="https://oxygen.example", email="synthetic@example.test";
function fixture(enabled) {
  const calls=[], auth={currentUser:null}, user={emailVerified:false};
  const sdk={
    sendPasswordResetEmail: async (...args)=>calls.push(["reset",...args]),
    signInWithEmailAndPassword: async()=>({user:(auth.currentUser=user)}),
    reload:async()=>{},
    sendEmailVerification: async (...args)=>calls.push(["verify",...args]),
    signOut: async()=>{auth.currentUser=null;}
  };
  const flow=nativeFirebaseFlow({enabled:true,expectedOrigin:origin,auth,sdk,
    location:{origin,pathname:"/auth/firebase/login",search:"?view=ignored",hash:"#qr-phone"},
    request:async()=>{throw Error("Provider actions must not create an Oxygen session.");},
    signupEnabled:true,emailActionReturnEnabled:enabled});
  return {flow,calls,auth,user};
}
for (const enabled of [undefined,false,true]) {
  test(`reset and fallback verification: return setting ${enabled}`,async()=>{
    const {flow,calls,auth,user}=fixture(enabled);
    const args=enabled?[{url:origin+"/auth/firebase/login",handleCodeInApp:false}]:[];
    assert.equal(await flow.resetPassword(email),"reset_reported");
    assert.deepEqual(calls[0],["reset",auth,email,...args]);
    assert.equal(await flow.resetPassword(email),"reset_reported");
    assert.equal(calls.length,1,"A second click cannot request another email during cooldown");
    assert.equal(await flow.login(email,"synthetic-only",true),"verification_pending");
    try {
      assert.equal(await flow.sendDefaultVerification(),"mail_accepted");
      assert.deepEqual(calls[1],["verify",user,...args]);
    } finally { await flow.cancelVerification(); }
  });
}
test("reset request control stays visible and reopens on its actual deadline even after a delayed timer",()=>{
  let time=0,next; const btn={hidden:false,disabled:true,textContent:"Forgot password?"};
  showResetCooldown(btn,RESET_WAIT_MS,{now:()=>time,later:(fn,delay)=>{assert.ok(delay>0&&delay<=1000);next=fn;}});
  assert.equal(btn.hidden,false);assert.equal(btn.disabled,true);assert.equal(btn.textContent,"Request again in 60s");
  time=59_050;next();assert.equal(btn.textContent,"Request again in 1s");
  time=62_500;next();assert.deepEqual(btn,{hidden:false,disabled:false,textContent:"Forgot password?"});
});
