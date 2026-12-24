import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import test from "node:test";

const script=fs.readFileSync(new URL("../web/js/drive-picker.js",import.meta.url),"utf8");
const tick=()=>new Promise(resolve=>setImmediate(resolve));

function fixture({deferred=false}={}){
  const nodes={};
  for(const id of ["status","pick","import","disconnect"]){
    nodes[id]={disabled:id==="pick"||id==="import",textContent:"",listener:null,
      addEventListener(event,fn){this.listener=fn;}};
  }
  const calls=[];
  let callback, access="old-fixture-token", resolveInitial, loads=0;
  const reply=data=>({ok:true,json:async()=>data});
  const token=()=>({accessToken:access,pickerKey:"public-fixture",appId:"42"});
  class Builder{
    setOAuthToken(){return this;}setDeveloperKey(){return this;}setAppId(){return this;}
    setOrigin(){return this;}addView(){return this;}setCallback(fn){callback=fn;return this;}
    build(){return {setVisible(){}};}
  }
  const box={
    document:{querySelector(selector){return selector.startsWith("#")?nodes[selector.slice(1)]:{content:"fixture-context"};}},
    location:{origin:"https://oxygen.example"},
    gapi:{load(_,fn){loads++;fn();}},
    google:{picker:{DocsView:class{setMode(){return this;}},DocsViewMode:{LIST:"list"},ViewId:{DOCS:"docs"},PickerBuilder:Builder,Action:{PICKED:"picked",CANCEL:"cancel"}}},
    addEventListener(){},confirm(){throw Error("Unexpected file read");},
    fetch(path){
      calls.push(path);
      if(path==="/provider-auth/drive/token"){
        if(deferred&&calls.length===1)return new Promise(resolve=>{resolveInitial=()=>resolve(reply(token()));});
        return Promise.resolve(reply(token()));
      }
      if(path==="/provider-auth/drive/disconnect")return Promise.resolve(reply({disconnected:true}));
      throw Error("Unexpected Google/file request "+path);
    },
  };
  box.window=box;
  vm.runInNewContext(script,box);
  return {nodes,calls,change(){access="new-fixture-token";},
    selected(){callback({action:"picked",docs:[{id:"fixture-selected"}]});},
    resolveInitial:()=>resolveInitial(),loads:()=>loads};
}
test("old Picker selection is never imported with a new authorization token",async()=>{
  const f=fixture();await tick();
  assert.equal(f.nodes.pick.disabled,false);
  f.nodes.pick.listener();f.selected();
  assert.equal(f.nodes.import.disabled,false);
  f.change();
  await f.nodes.import.listener();
  assert.match(f.nodes.status.textContent,/authorization changed/);
  assert.deepEqual(f.calls,["/provider-auth/drive/token","/provider-auth/drive/token"]);
  assert.equal(f.nodes.pick.disabled,true);
  assert.equal(f.nodes.import.disabled,true);
});
test("late initialization cannot restore the Picker after local disconnect",async()=>{
  const f=fixture({deferred:true});
  await f.nodes.disconnect.listener();
  f.resolveInitial();await tick();
  assert.equal(f.loads(),0);
  assert.equal(f.nodes.pick.disabled,true);
  assert.match(f.nodes.status.textContent,/Disconnected from this Oxygen login/);
  assert.deepEqual(f.calls,["/provider-auth/drive/token","/provider-auth/drive/disconnect"]);
});
