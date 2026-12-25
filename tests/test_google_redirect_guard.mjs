import test from "node:test";
import assert from "node:assert/strict";
import {nativeFirebaseFlow} from "../guest/unified-auth-ui/native-firebase-flow.mjs";

const origin="https://oxygen.example", key="oxygen.google.redirect.v1.fixture-project";
function fixture(opts={}) {
  const calls=[], store=new Map(), auth={currentUser:null}, redirectAuth={}, user={emailVerified:true};
  const location={origin,pathname:"/auth/firebase/login",search:"",hash:"",replace:(path)=>calls.push(["replace",path]),...opts.location};
  const tab={setItem:(k,v)=>store.set(k,v),getItem:(k)=>store.get(k)??null,removeItem:(k)=>store.delete(k)};
  const sdk={
    GoogleAuthProvider:class {setCustomParameters(params){calls.push(["params",params]);}},
    signInWithRedirect:async a=>calls.push(["redirect",a]),
    signInWithPopup:async a=>{calls.push(["popup",a]);return {user};},
    getRedirectResult:async a=>{calls.push(["result",a]);if(opts.changeModeOnResult)location.hash="#signup";return opts.result===undefined?{operationType:"signIn",providerId:"google.com",user}:opts.result;},
    reload:async a=>{calls.push(["reload",a]);if(opts.unverified)a.emailVerified=false;},
    getIdTokenResult:async()=>({signInProvider:opts.provider||"google.com",token:"fixture-id-token"}),
    signOut:async a=>calls.push(["signout",a])
  };
  const request=async(path,init)=>{calls.push(["request",path,init]);return {ok:true,json:async()=>({ok:true})};};
  const flow=nativeFirebaseFlow({enabled:true,expectedOrigin:origin,identity:"fixture-only",location,auth,sdk,request,signupEnabled:true,googleEnabled:true,
    getRedirectAuth:opts.popupOnly?null:()=>redirectAuth,redirectProject:"fixture-project",getTabStorage:()=>tab});
  return {flow,calls,store,auth,redirectAuth,user};
}
test("popup remains available without reviewed redirect mode",async()=>{
  const {flow,calls,auth}=fixture({popupOnly:true});
  assert.equal(flow.startGoogleRedirect,undefined);
  assert.equal(await flow.googleLogin(),"signed_in");
  assert.deepEqual(calls.find(c=>c[0]==="popup"),["popup",auth]);
  assert.deepEqual(calls.at(-1),["replace","/"]);
});
test("verified redirect requires one tab marker and exchanges only verified SDK token",async()=>{
  const {flow,calls,store,redirectAuth}=fixture();
  assert.equal(await flow.finishGoogleRedirect(),"no_redirect");
  assert.equal(calls.length,0);
  await flow.startGoogleRedirect();
  assert.ok(store.has(key));
  assert.deepEqual(calls[1],["redirect",redirectAuth]);
  assert.equal(await flow.finishGoogleRedirect(),"signed_in");
  assert.ok(!store.has(key));
  assert.deepEqual(calls.find(c=>c[0]==="signout"),["signout",redirectAuth]);
  const [_,path,init]=calls.find(c=>c[0]==="request");
  assert.equal(path,"/auth/firebase/session");
  assert.equal(init.mode,"same-origin");assert.equal(init.credentials,"same-origin");assert.equal(init.redirect,"error");
  assert.deepEqual(JSON.parse(init.body),{idToken:"fixture-id-token"});
  assert.deepEqual(calls.at(-1),["replace","/"]);
  assert.equal(await flow.finishGoogleRedirect(),"no_redirect");
});
for (const [name,opts] of [["missing SDK result",{result:null}],["wrong provider",{provider:"apple.com"}],["unverified email",{unverified:true}]]){
  test("redirect rejects "+name,async()=>{
    const {flow,store,calls}=fixture(opts);store.set(key,String(Date.now()));
    await assert.rejects(flow.finishGoogleRedirect());
    assert.ok(!store.has(key));
    assert.equal(calls.filter(c=>c[0]==="request"||c[0]==="replace").length,0);
  });
}
test("cross-origin, query injection and stale marker fail closed",async()=>{
  assert.equal(fixture({location:{origin:"https://incorrect.invalid"}}).flow,null);
  const bad=fixture({location:{search:"?next=https://incorrect.invalid"}});
  await assert.rejects(bad.flow.startGoogleRedirect());
  assert.equal(bad.calls.length,0);
  const stale=fixture();stale.store.set(key,String(Date.now()-11*60*1000));
  await assert.rejects(stale.flow.finishGoogleRedirect());
  assert.equal(stale.calls.length,0);
});

test("provider completion cannot exchange after auth mode changes while SDK result is pending",async()=>{
  const {flow,store,calls}=fixture({changeModeOnResult:true});
  store.set(key,String(Date.now()));
  await assert.rejects(flow.finishGoogleRedirect());
  assert.equal(calls.filter(c=>c[0]==="request"||c[0]==="replace").length,0);
  assert.ok(!store.has(key));
});
