import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
import test from "node:test";

const script=fs.readFileSync(new URL("../web/js/drive-picker.js",import.meta.url),"utf8");
const tick=()=>new Promise(resolve=>setImmediate(resolve));

function fixture({deferred=false, file={id:"fixture-selected",name:"fixture.py",mimeType:"application/octet-stream",size:"8"}, chunks=[Buffer.from("print(1)")], confirmImport=true,maxBytes=20*1024*1024,uploadError=null,disconnectResult={disconnected:true},deferMeta=false}={}){
  const nodes={};
  for(const id of ["status","selection","upload-limit","pick","import","disconnect","clear-selection","cancel-import"]){
    nodes[id]={disabled:id==="pick"||id==="import",textContent:"",listener:null,
      addEventListener(event,fn){this.listener=fn;}};
  }
  const calls=[],views=[],uploads=[];
  let callback, access="old-fixture-token", resolveInitial, resolveMetadata, loads=0, confirmed=0, canceled=0;
  const reply=data=>({ok:true,json:async()=>data});
  const token=()=>({accessToken:access,pickerKey:"public-fixture",appId:"42",maxBytes});
  class View{
    constructor(id){this.id=id;this.folders=false;this.selectFolder=true;views.push(this);}
    setMode(mode){this.mode=mode;return this;}
    setIncludeFolders(value){this.folders=value;return this;}
    setSelectFolderEnabled(value){this.selectFolder=value;return this;}
  }
  class Builder{
    setOAuthToken(){return this;}setDeveloperKey(){return this;}setAppId(){return this;}
    setOrigin(){return this;}addView(){return this;}setCallback(fn){callback=fn;return this;}
    build(){return {setVisible(){}};}
  }
  const box={
    document:{querySelector(selector){return selector.startsWith("#")?nodes[selector.slice(1)]:{content:"fixture-context"};}},
    location:{origin:"https://oxygen.example"},
    AbortController, btoa,
    gapi:{load(_,config){loads++;config.callback();}},
    google:{picker:{DocsView:View,DocsViewMode:{LIST:"list"},ViewId:{DOCS:"docs",PDFS:"pdfs"},PickerBuilder:Builder,Action:{PICKED:"picked",CANCEL:"cancel",ERROR:"error"}}},
    addEventListener(){},confirm(){confirmed++;return confirmImport;},
    fetch(path,opts){
      calls.push(path);
      if(path==="/provider-auth/drive/token"){
        if(deferred&&calls.length===1)return new Promise(resolve=>{resolveInitial=()=>resolve(reply(token()));});
        return Promise.resolve(reply(token()));
      }
      if(path==="/provider-auth/drive/disconnect")return Promise.resolve(reply(disconnectResult));
      if(path.includes("?fields="))return deferMeta?new Promise(resolve=>{resolveMetadata=()=>resolve(reply(file));}):Promise.resolve(reply(file));
      if(path.endsWith("?alt=media")||path.includes("/export?mimeType=")){
        assert.equal(opts.headers.Authorization,"Bearer "+access);
        assert.equal(opts.redirect,"error");assert.equal(opts.credentials,"omit");
        let index=0;
        return Promise.resolve({ok:true,headers:{get(){return null;}},body:{getReader(){return {
          async read(){return index<chunks.length?{done:false,value:chunks[index++]}:{done:true};},
          async cancel(){canceled++;}
        };}}});
      }
      if(path==="/api/workspace"){
        const payload=JSON.parse(opts.body);
        assert.equal(opts.headers["X-Oxygen-Workspace-Context"],"fixture-context");
        uploads.push(payload);return Promise.resolve(uploadError?{ok:false,status:uploadError.status,json:async()=>({error:uploadError.error})}:reply({id:"fixture-private-space-id"}));
      }
      throw Error("Unexpected Google/file request "+path);
    },
  };
  box.window=box;
  vm.runInNewContext(script,box);
  return {nodes,calls,views,uploads,change(){access="new-fixture-token";},
    selected(){callback({action:"picked",docs:[{id:"fixture-selected",name:file.name}]});},
    resolveInitial:()=>resolveInitial(),resolveMetadata:()=>resolveMetadata(),loads:()=>loads,confirmed:()=>confirmed,canceled:()=>canceled};
}
async function choose(f){await tick();assert.equal(f.nodes.pick.disabled,false);f.nodes.pick.listener();f.selected();assert.equal(f.nodes.import.disabled,false);}
test("old Picker selection is never imported with a new authorization token",async()=>{
  const f=fixture();await choose(f);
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
  assert.match(f.nodes.status.textContent,/Disconnected from this ChatTPG login/);
  assert.deepEqual(f.calls,["/provider-auth/drive/token","/provider-auth/drive/disconnect"]);
});
test("folder browsing and PDF view, explicit single-file confirmation, private code import",async()=>{
  const f=fixture();await choose(f);
  assert.deepEqual(f.views.map(v=>[v.id,v.mode]),[["docs","list"],["pdfs","list"]]);
  assert.equal(f.views[0].folders,true);assert.equal(f.views[0].selectFolder,false);
  assert.equal(f.nodes.selection.textContent,"fixture.py");
  await f.nodes.import.listener();
  assert.equal(f.confirmed(),1);assert.equal(f.uploads.length,1);
  assert.equal(f.uploads[0].action,"upload");assert.equal(f.uploads[0].name,"fixture.py");
  assert.equal(Buffer.from(f.uploads[0].data,"base64").toString(),"print(1)");
  assert.match(f.nodes.status.textContent,/Imported into private Space/);
});
test("notebook Office and common images accepted by selected extension and matching MIME",async()=>{
  for(const [name,mimeType] of [["notebook.ipynb","application/x-ipynb+json"],["document.docx","application/vnd.openxmlformats-officedocument.wordprocessingml.document"],["slides.pptx","application/vnd.openxmlformats-officedocument.presentationml.presentation"],["sheet.xlsx","application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"],["photo.png","image/png"],["paper.pdf","application/pdf"]]){
    const f=fixture({file:{id:"fixture-selected",name,mimeType,size:"8"}});await choose(f);await f.nodes.import.listener();assert.equal(f.uploads[0].name,name);
  }
});
test("Google-native documents export only after confirmation and save resulting Office format",async()=>{
  const f=fixture({file:{id:"fixture-selected",name:"My Google document",mimeType:"application/vnd.google-apps.document"}});await choose(f);await f.nodes.import.listener();
  assert.equal(f.confirmed(),1);assert.equal(f.uploads[0].name,"My Google document.docx");
  assert.ok(f.calls.some(x=>x.includes("/export?mimeType=")));assert.ok(!f.calls.some(x=>x.endsWith("?alt=media")));
});
test("unsupported, mismatched, trashed and oversized metadata do not download or upload",async()=>{
  for(const file of [{name:"a.exe",mimeType:"application/octet-stream",size:"1"},{name:"a.pdf",mimeType:"image/png",size:"1"},{name:"a.txt",mimeType:"text/plain",trashed:true,size:"1"},{name:"a.txt",mimeType:"text/plain",size:String(20*1024*1024+1)}]){
    const f=fixture({file:{id:"fixture-selected",...file}});await choose(f);await f.nodes.import.listener();
    assert.equal(f.confirmed(),0);assert.equal(f.uploads.length,0);assert.equal(f.calls.length,3);
  }
});
test("cancel confirmation prevents provider content download and upload",async()=>{
  const f=fixture({confirmImport:false});await choose(f);await f.nodes.import.listener();
  assert.equal(f.confirmed(),1);assert.equal(f.uploads.length,0);assert.equal(f.calls.length,3);
});
test("20 MiB accepted, 20 MiB plus one streamed byte canceled before upload",async()=>{
  const limit=20*1024*1024, chunk=Buffer.alloc(1024*1024,65);
  const file={id:"fixture-selected",name:"big.txt",mimeType:"text/plain",size:String(limit)};
  const f=fixture({file,chunks:Array(20).fill(chunk)});await choose(f);await f.nodes.import.listener();
  assert.equal(Buffer.from(f.uploads[0].data,"base64").length,limit);
  const g=fixture({file,chunks:[...Array(20).fill(chunk),Buffer.from("!")]});await choose(g);await g.nodes.import.listener();
  assert.equal(g.uploads.length,0);assert.equal(g.canceled(),1);
});

test("active durable storage limit is displayed and enforced before content download",async()=>{
  const f=fixture({maxBytes:1024*1024,file:{id:"fixture-selected",name:"large.txt",mimeType:"text/plain",size:"1048577"}});await choose(f);
  assert.match(f.nodes["upload-limit"].textContent,/1 MiB \(current storage limit\)/);await f.nodes.import.listener();
  assert.match(f.nodes.status.textContent,/1 MiB/);assert.equal(f.uploads.length,0);assert.equal(f.confirmed(),0);
});


test("clear selection never reads metadata, cancel confirmation keeps selection",async()=>{
  const f=fixture({confirmImport:false});await choose(f);
  f.nodes["clear-selection"].listener();assert.equal(f.nodes.import.disabled,true);assert.equal(f.calls.length,1);
  f.nodes.pick.listener();f.selected();await f.nodes.import.listener();
  assert.equal(f.nodes.import.disabled,false);assert.match(f.nodes.status.textContent,/was not downloaded/);
  assert.equal(f.uploads.length,0);
});
test("cancel import before content transfer suppresses late metadata",async()=>{
  const f=fixture({deferMeta:true});await choose(f);
  const run=f.nodes.import.listener();await tick();
  assert.equal(f.nodes["cancel-import"].hidden,false);f.nodes["cancel-import"].listener();f.resolveMetadata();await run;
  assert.equal(f.uploads.length,0);assert.equal(f.confirmed(),0);assert.equal(f.nodes.pick.disabled,false);
  assert.match(f.nodes.status.textContent,/canceled before saving/);
});
test("known storage quota rejected, arbitrary error text never exposed",async()=>{
  for(const [reason,pattern] of [["Durable file storage limit reached. Permanently remove unneeded files from Trash.",/storage is full/],["internal-secret-value",/rejected the file format or size/]]){
    const f=fixture({uploadError:{status:400,error:reason}});await choose(f);await f.nodes.import.listener();
    assert.match(f.nodes.status.textContent,pattern);assert.doesNotMatch(f.nodes.status.textContent,/internal-secret-value/);
    assert.doesNotMatch(f.nodes.status.textContent,/Imported into/);
  }
});
test("disconnect requires server confirmation",async()=>{
  const f=fixture({disconnectResult:{disconnected:false}});await choose(f);await f.nodes.disconnect.listener();
  assert.match(f.nodes.status.textContent,/Server cleanup was not confirmed/);assert.equal(f.nodes.pick.disabled,true);
});
