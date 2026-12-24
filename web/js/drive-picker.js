"use strict";
const statusLine = document.querySelector("#status");
const selectionLine = document.querySelector("#selection");
const limitLine = document.querySelector("#upload-limit");
const pickButton = document.querySelector("#pick");
const importButton = document.querySelector("#import");
const clearButton = document.querySelector("#clear-selection");
const cancelButton = document.querySelector("#cancel-import");
const context = document.querySelector('meta[name="oxygen-workspace"]').content;
let token = null, selected = null, picker = null, generation = 0, operation = null;
let saving = false;
class DriveError extends Error {}
const maximum = 20*1024*1024;
let limit = 0;
const limitLabel = () => `${limit/1024/1024} MiB`;
function setLimit(grant){
    if(!Number.isSafeInteger(grant.maxBytes)||grant.maxBytes<1||grant.maxBytes>maximum)throw new DriveError("Storage limit unavailable. Reconnect to check the current limit.");
    limit=grant.maxBytes;limitLine.textContent="Up to "+limitLabel()+(limit<maximum?" (current storage limit)":"");
}
const types = Object.freeze({
    ".txt":["text/plain"], ".csv":["text/csv","text/plain","application/csv","application/vnd.ms-excel"],
    ".tsv":["text/tab-separated-values","text/plain"], ".md":["text/markdown","text/plain","text/x-markdown"],
    ".markdown":["text/markdown","text/plain","text/x-markdown"], ".json":["application/json","text/plain","text/json"],
    ".py":["text/plain","text/x-python","application/x-python","application/x-python-code"],
    ".ipynb":["application/x-ipynb+json","application/json","text/plain"],
    ".pdf":["application/pdf"],
    ".docx":["application/vnd.openxmlformats-officedocument.wordprocessingml.document"],
    ".xlsx":["application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"],
    ".pptx":["application/vnd.openxmlformats-officedocument.presentationml.presentation"],
    ".png":["image/png"], ".jpg":["image/jpeg"], ".jpeg":["image/jpeg"],
    ".webp":["image/webp"], ".gif":["image/gif"], ".bmp":["image/bmp","image/x-ms-bmp"],
});
const nativeExports = Object.freeze({
    "application/vnd.google-apps.document":[".docx",types[".docx"][0]],
    "application/vnd.google-apps.spreadsheet":[".xlsx",types[".xlsx"][0]],
    "application/vnd.google-apps.presentation":[".pptx",types[".pptx"][0]],
});
const suffixOf=name=>name.toLowerCase().match(/\.[a-z0-9]+$/)?.[0]||"";
function safeName(name){return typeof name==="string" && name.length>0 && name.length<=160 && !/[\\/:\x00-\x1f\x7f-\x9f]/.test(name);}
function filePlan(file,id) {
    if(file.id!==id || file.trashed || !safeName(file.name))return null;
    if(Object.hasOwn(nativeExports,file.mimeType)) {
        const [suffix,exportType]=nativeExports[file.mimeType];
        const name=file.name.toLowerCase().endsWith(suffix)?file.name:file.name+suffix;
        return safeName(name)?{name,exportType,size:null}:null;
    }
    const suffix=suffixOf(file.name), permitted=Object.hasOwn(types,suffix)&&types[suffix];
    // Drive sometimes labels uploaded code/notebooks as binary downloads. The
    // backend still validates UTF-8, image format, PDF or bounded Office ZIP.
    if(!permitted || !(permitted.includes(file.mimeType) || file.mimeType==="application/octet-stream"))return null;
    if(!/^\d+$/.test(file.size||"") || !Number.isSafeInteger(Number(file.size)) || Number(file.size)<1 || Number(file.size)>limit)return null;
    return {name:file.name,exportType:null,size:Number(file.size)};
}
function clearSelection(){selected=null;importButton.disabled=true;clearButton.hidden=true;selectionLine.hidden=true;selectionLine.textContent="";}
function showSelection(choice){
    selected=choice;importButton.disabled=false;clearButton.hidden=false;
    selectionLine.textContent=choice.name;selectionLine.hidden=false;
}
clearButton.addEventListener("click",()=>{
    generation++;clearSelection();if(picker)picker.setVisible(false);
    statusLine.textContent="Selection cleared. Choose another file.";
});
cancelButton.addEventListener("click",()=>{
    if(!operation||saving)return;
    generation++;operation.abort();operation=null;cancelButton.hidden=true;
    if(token)pickButton.disabled=false;
    statusLine.textContent="Import canceled before saving to private Space. Choose the file again to retry.";
});
async function post(path, payload={}, signal){
    const response = await fetch(path,{method:"POST",credentials:"same-origin",headers:{
        "Content-Type":"application/json","X-Oxygen-Workspace-Context":context},body:JSON.stringify(payload),cache:"no-store",signal});
    if(!response.ok){
        if(path==="/api/workspace"){
            // Never display arbitrary server/provider error content; the local
            // backend may return a known, actionable quota message.
            let message="Private Space did not confirm the upload. Check your Space before retrying.";
            if(response.status===401||response.status===403)message="Your workspace connection changed. Sign in again before retrying.";
            else{
                let reason;try{reason=(await response.json()).error;}catch{}
                if(reason==="Durable file limit is 1 MiB per file.")message="The current durable storage limit is 1 MiB per file. Choose a smaller file.";
                else if(reason==="Durable file storage limit reached. Permanently remove unneeded files from Trash."||reason==="Storage limit of 512 MiB reached.")message="Private Space storage is full. Review existing files and Trash before retrying.";
                else if(response.status===413)message="The workspace rejected the upload size. Choose a smaller file.";
                else if(response.status===400)message="Private Space rejected the file format or size. Choose a supported file and retry.";
            }
            throw new DriveError(message);
        }
        throw new DriveError("Connection changed or expired. Return to the workspace to reconnect.");
    }
    return response.json();
}
async function init(){
    const run = generation;
    try {
        const granted=await post("/provider-auth/drive/token");
        if(run!==generation)return;
        setLimit(granted);token=granted;
        if(!window.gapi) throw Error();
        const failed=()=>{if(run===generation){statusLine.textContent="Google Picker did not load. Return to the workspace and try again.";}};
        gapi.load("picker",{callback:()=>{if(run===generation&&token){pickButton.disabled=false;statusLine.textContent="Connected. Choose a file to browse your Google Drive.";}},onerror:failed,timeout:15000,ontimeout:failed});
    } catch {if(run===generation)statusLine.textContent="Connection unavailable. Return to the workspace and reconnect.";}
}
pickButton.addEventListener("click",()=>{
    if(!token) return;
    const run=++generation;
    clearSelection();
    if(picker)picker.setVisible(false);
    try {
        // Official Drive browser: include folders, allow navigation but never
        // select a folder. Do not use Drive API listing or broaden Drive.file.
        const all=new google.picker.DocsView(google.picker.ViewId.DOCS)
            .setMode(google.picker.DocsViewMode.LIST).setIncludeFolders(true).setSelectFolderEnabled(false);
        const pdfs=new google.picker.DocsView(google.picker.ViewId.PDFS).setMode(google.picker.DocsViewMode.LIST);
        picker=new google.picker.PickerBuilder().setOAuthToken(token.accessToken).setDeveloperKey(token.pickerKey)
          .setAppId(token.appId).setOrigin(location.origin).addView(all).addView(pdfs).setCallback(data=>{
              if(run!==generation || !token) return;
              if(data.action===google.picker.Action.PICKED && data.docs?.length===1){
                  const chosen=data.docs[0],id=chosen.id;
                  if(typeof id==="string" && /^[A-Za-z0-9_-]{1,180}$/.test(id)){
                      showSelection({id,accessToken:token.accessToken,name:safeName(chosen.name)?chosen.name:"One file selected"});
                      statusLine.textContent="File selected. Confirm to save it privately.";
                  }else statusLine.textContent="The file selection could not be verified. Choose one file again.";
              } else if(data.action===google.picker.Action.PICKED){statusLine.textContent="Choose exactly one file.";}
              else if(data.action===google.picker.Action.CANCEL){statusLine.textContent="Selection canceled.";}
              else if(data.action===google.picker.Action.ERROR){statusLine.textContent="Google Picker could not load. Try again or reconnect.";}
          }).build();
        picker.setVisible(true);
    } catch {statusLine.textContent="Google Picker could not open. Reconnect and try again.";}
});
async function boundedFile(response, run){
    if(!response.ok || !response.body)throw new DriveError(response.status===401||response.status===403?"Google denied access or authorization expired. Reconnect and choose the file again.":"Google could not download or export this file.");
    const advertised=response.headers.get("Content-Length");
    if(advertised!==null&&Number(advertised)>limit)throw new DriveError("File exceeds "+limitLabel()+".");
    const reader=response.body.getReader(), chunks=[]; let size=0;
    try {
        for(;;){
            const chunk=await reader.read();if(chunk.done)break;
            size+=chunk.value.length;
            if(size>limit || run!==generation)throw new DriveError("File exceeds "+limitLabel()+" or import was canceled.");
            chunks.push(chunk.value);
        }
    } catch(error){try{await reader.cancel();}catch{}throw error;}
    if(!size)throw new DriveError("File is empty.");
    const bytes=new Uint8Array(size);let offset=0;
    for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.length;}
    // Each non-final block is divisible by three, so encoded blocks can be
    // joined without interior base64 padding or huge argument lists.
    const encoded=[];
    for(let i=0;i<size;i+=24576)encoded.push(btoa(String.fromCharCode(...bytes.subarray(i,i+24576))));
    return {data:encoded.join(""),size};
}
importButton.addEventListener("click",async()=>{
    if(!token || !selected) return;
    const run=++generation, choice=selected, id=choice.id; clearSelection();pickButton.disabled=true;
    operation=new AbortController();const signal=operation.signal;cancelButton.hidden=false;
    statusLine.textContent="Checking the selected file’s size and type…";
    try {
        const granted=await post("/provider-auth/drive/token",{},signal);
        if(run!==generation) return;
        if(granted.accessToken!==choice.accessToken){
            token=null;statusLine.textContent="Drive authorization changed. Return to the workspace and select the file again.";return;
        }
        setLimit(granted);token=granted;
        const headers={Authorization:"Bearer "+token.accessToken}, base="https://www.googleapis.com/drive/v3/files/"+encodeURIComponent(id);
        const options={headers,redirect:"error",cache:"no-store",credentials:"omit",signal};
        const m=await fetch(base+"?fields=id,name,mimeType,size,trashed",options);
        if(!m.ok)throw new DriveError("Cannot read this selected file. Reconnect or choose another file.");
        const file=await m.json();if(run!==generation)return;
        const plan=filePlan(file,id);
        if(!plan){statusLine.textContent="Choose a supported file up to "+limitLabel()+" (PDF, Office, text, code, notebooks or common images). Folders, shortcuts and other unsupported types cannot be imported.";return;}
        const size=plan.size!==null?(plan.size>=1024*1024?(plan.size/1024/1024).toFixed(2)+" MiB":Math.ceil(plan.size/1024)+" KiB"):"export size not yet known";
        if(!confirm("Import "+plan.name+" ("+size+")"+(plan.exportType?" (exported from Google)":"")+" to your private Space? Nothing will be sent to a model.")){
            showSelection({...choice,name:plan.name});statusLine.textContent="Import canceled. The selected file was not downloaded.";return;
        }
        statusLine.textContent="Importing the selected file…";
        const url=plan.exportType?base+"/export?mimeType="+encodeURIComponent(plan.exportType):base+"?alt=media";
        const download=await boundedFile(await fetch(url,options),run);
        if(run!==generation)return;
        if(plan.size!==null&&plan.size!==download.size)throw new DriveError("The file changed while downloading. Choose it again.");
        saving=true;cancelButton.hidden=true;
        statusLine.textContent="Saving the selected file into private Space…";
        const saved=await post("/api/workspace",{action:"upload",folder:"",name:plan.name,data:download.data},signal);
        if(run!==generation)return;
        if(typeof saved.id!=="string"||!saved.id)throw new DriveError("Private Space did not confirm the upload. Check your Space before retrying.");
        statusLine.textContent="Imported into private Space. Nothing was sent to a model.";
    } catch(error){if(run===generation)statusLine.textContent="Import failed. "+(error instanceof DriveError?error.message:"The request failed. Check your connection and private Space before retrying.");}
    finally{if(run===generation){operation=null;saving=false;cancelButton.hidden=true;if(token)pickButton.disabled=false;}}
});
document.querySelector("#disconnect").addEventListener("click",async()=>{
    generation++;token=null;clearSelection();if(operation)operation.abort();operation=null;saving=false;cancelButton.hidden=true;if(picker)picker.setVisible(false);
    pickButton.disabled=true;
    try{const result=await post("/provider-auth/drive/disconnect");if(result.disconnected!==true)throw new DriveError("Disconnect not confirmed.");statusLine.textContent="Disconnected from this ChatTPG login. Google authorization was not revoked.";}
    catch{statusLine.textContent="Disconnected in this page. Server cleanup was not confirmed.";}
});
addEventListener("pagehide",()=>{generation++;token=null;selected=null;if(operation)operation.abort();});
init();
