"use strict";
const statusLine = document.querySelector("#status");
const pickButton = document.querySelector("#pick");
const importButton = document.querySelector("#import");
const context = document.querySelector('meta[name="oxygen-workspace"]').content;
let token = null, selected = null, picker = null, generation = 0;
const limit = 2*1024*1024;
const types = {"text/plain":".txt","text/csv":".csv","application/pdf":".pdf","text/markdown":".md","application/json":".json"};
async function post(path, payload={}){
    const response = await fetch(path,{method:"POST",credentials:"same-origin",headers:{
        "Content-Type":"application/json","X-Oxygen-Workspace-Context":context},body:JSON.stringify(payload),cache:"no-store"});
    if(!response.ok) throw Error("Connection changed or expired.");
    return response.json();
}
async function init(){
    const run = generation;
    try {
        const granted=await post("/provider-auth/drive/token");
        if(run!==generation)return;
        token=granted;
        if(!window.gapi) throw Error();
        gapi.load("picker",()=>{if(run===generation&&token){pickButton.disabled=false; statusLine.textContent="Choose an individual Google Drive file."; }});
    } catch { if(run===generation)statusLine.textContent="Connection unavailable. Return to Oxygen and reconnect."; }
}
pickButton.addEventListener("click",()=>{
    if(!token) return;
    const run=generation;
    selected=null; importButton.disabled=true;
    const view=new google.picker.DocsView(google.picker.ViewId.DOCS).setMode(google.picker.DocsViewMode.LIST);
    picker=new google.picker.PickerBuilder().setOAuthToken(token.accessToken).setDeveloperKey(token.pickerKey)
      .setAppId(token.appId).setOrigin(location.origin).addView(view).setCallback(data=>{
          if(run!==generation || !token) return;
          if(data.action===google.picker.Action.PICKED && data.docs?.length===1){
              const id=data.docs[0].id;
              if(typeof id==="string" && /^[A-Za-z0-9_-]{1,180}$/.test(id)){
                  selected={id,accessToken:token.accessToken}; importButton.disabled=false; statusLine.textContent="File selected. Review and import only if you want it saved to Oxygen Space.";
              }
          } else if(data.action===google.picker.Action.CANCEL){statusLine.textContent="Selection canceled.";}
      }).build();
    picker.setVisible(true);
});
importButton.addEventListener("click",async()=>{
    if(!token || !selected) return;
    const run=++generation, choice=selected, id=choice.id; selected=null; importButton.disabled=true; pickButton.disabled=true;
    try {
        // Revalidate the authenticated Oxygen session before reading Google data.
        const granted=await post("/provider-auth/drive/token");
        if(run!==generation) return;
        if(granted.accessToken!==choice.accessToken){
            token=null;
            statusLine.textContent="Drive authorization changed. Return to Oxygen and select the file again.";
            return;
        }
        token=granted;
        const headers={Authorization:"Bearer "+token.accessToken}, base="https://www.googleapis.com/drive/v3/files/"+encodeURIComponent(id);
        const m=await fetch(base+"?fields=id,name,mimeType,size",{headers,redirect:"error",cache:"no-store"});
        if(!m.ok) throw Error();
        const file=await m.json();
        if(file.id!==id || !(file.mimeType in types) || typeof file.name!=="string" ||
            !file.name.toLowerCase().endsWith(types[file.mimeType]) || !/^\d+$/.test(file.size||"") || Number(file.size)>limit) {
            statusLine.textContent="Choose a TXT, CSV, MD, JSON or PDF file under 2 MiB."; return;
        }
        if(run!==generation) return;
        if(!confirm("Import "+file.name+" to your private Oxygen Space?")) {statusLine.textContent="Import canceled."; return;}
        const r=await fetch(base+"?alt=media",{headers,redirect:"error",cache:"no-store"});
        if(!r.ok || !r.body) throw Error();
        const reader=r.body.getReader(); let size=0, binary="";
        for(;;){
            const chunk=await reader.read();
            if(chunk.done)break;
            size+=chunk.value.length;
            if(size>limit || run!==generation){await reader.cancel();throw Error();}
            for(let i=0;i<chunk.value.length;i+=8192)binary+=String.fromCharCode(...chunk.value.subarray(i,i+8192));
        }
        if(run!==generation)return;
        await post("/api/workspace",{action:"upload",folder:"",name:file.name,data:btoa(binary)});
        statusLine.textContent="Imported into private Space. Nothing was sent to a model.";
    } catch { if(run===generation)statusLine.textContent="Import failed. No successful upload was confirmed."; }
    finally {if(token&&run===generation)pickButton.disabled=false;}
});
document.querySelector("#disconnect").addEventListener("click",async()=>{
    generation++; token=null; selected=null; if(picker)picker.setVisible(false);
    pickButton.disabled=true; importButton.disabled=true;
    try{await post("/provider-auth/drive/disconnect");statusLine.textContent="Disconnected from this Oxygen login. Google authorization was not revoked.";}
    catch{statusLine.textContent="Disconnected in this page. Server cleanup was not confirmed.";}
});
addEventListener("pagehide",()=>{generation++;token=null;selected=null;});
init();
