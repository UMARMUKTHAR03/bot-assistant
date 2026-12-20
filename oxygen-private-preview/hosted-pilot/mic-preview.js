"use strict";
(() => {
  const $=id=>document.getElementById(id), status=$("mic-status"), lang=$("mic-language");
  const start=$("mic-start"), stop=$("mic-stop"), discard=$("mic-discard"), send=$("mic-send"), add=$("mic-copy-draft");
  const inline=!!$("mic-inline");
  const names={auto:"Auto-detect",ar:"Arabic",en:"English",es:"Spanish",fr:"French",hi:"Hindi",ja:"Japanese",ta:"Tamil",te:"Telugu",zh:"Chinese"};
  const interimOpt=$("mic-allow-interim"), interimResult=$("mic-interim-result"), wave=$("mic-wave");
  let active=null, csrf, ready=null, final="", sent=false, interimCount=0, interimJob=null, finalJob=null, canPreview=false,draftSlot=null;
  let limits={seconds:5,bytes:160000,previewBytes:0,previewCount:0};
  const draft=()=> $("typed-message") || $("prompt");
  function recordingLanguage() {
    if(!inline)return lang.value;
    const preferred=typeof dictationLanguage==="string"?dictationLanguage.split("-")[0]:"";
    return [...lang.options].some(opt=>opt.value===preferred)?preferred:lang.value;
  }
  function update() {
    start.disabled=!!active||!!ready||!!finalJob||sent;
    lang.disabled=!!active||!!ready||sent;
    stop.disabled=active?.phase!=="recording";
    discard.disabled=!active&&!ready&&!finalJob;
    send.disabled=!ready||sent||!!interimJob;
    if(interimOpt)interimOpt.disabled=!!active||!!ready||interimCount>=limits.previewCount||sent;
    if(wave){wave.hidden=inline?false:(!active?.interim||active.phase!=="recording");
      wave.setAttribute("aria-pressed",String(!!active?.wave));}
    add.disabled=!final || !draft() || $("typed-section")?.hidden === true;
    if(inline)document.dispatchEvent(new CustomEvent("oxygen-mic-state",{detail:{
      phase:active?.phase||((ready||finalJob)?"transcribing":"idle"),message:status.textContent}}));
  }
  function release(s) {
    clearTimeout(s.timer);clearTimeout(s.flush);clearTimeout(s.startTimeout);
    s.media?.getTracks().forEach(track=>track.stop());
    if(s.node){s.node.port.onmessage=null;s.node.disconnect();}
    if(s.ctx?.state!=="closed")void s.ctx?.close().catch(()=>{});
  }
  function reset(message) {
    if(active){const s=active;active=null;release(s);}
    if(finalJob){const j=finalJob;finalJob=null;j.abort();}
    if(interimJob){const j=interimJob;interimJob=null;j.abort();}
    if(draftSlot?.field.value===draftSlot?.applied && draftSlot) {
      draftSlot.field.value=draftSlot.base;draftSlot.field.dispatchEvent(new Event("input",{bubbles:true}));
    }
    draftSlot=null;
    ready=null;final="";
    if(inline)interimCount=0;$("mic-result").textContent="";
    if(interimResult)interimResult.textContent="";
    if(interimOpt)interimOpt.checked=false;
    status.textContent=message;update();
  }
  function join(s) {
    const bytes=new Uint8Array(s.size);let pos=0;
    for(const part of s.parts){bytes.set(part,pos);pos+=part.length;}
    return bytes;
  }
  function updateDraft(text){
    const field=draft();
    if(!field||!draftSlot||field!==draftSlot.field)return "unavailable";
    if(field.value!==draftSlot.applied)return "edited";
    const next=draftSlot.base+(draftSlot.base&&!/\s$/.test(draftSlot.base)?" ":"")+text;
    if(field.maxLength>=0&&next.length>field.maxLength)return "overflow";
    field.value=draftSlot.applied=next;field.dispatchEvent(new Event("input",{bubbles:true}));return "added";
  }
  function finish(s) {
    if(active!==s)return;
    active=null;release(s);
    if(s.size<9600){reset("That recording was too short.");return;}
    const bytes=join(s);
    ready={bytes,language:s.language,live:s.wave};
    status.textContent=inline?"Finishing transcript…":"Recording is ready in this tab. Send it to Groq or discard it.";update();
    if(inline&&!interimJob)send.click();
  }
  function stopping(){
    const s=active;if(s?.phase!=="recording")return;
    s.phase="stopping";clearTimeout(s.timer);update();s.node.port.postMessage("flush");
    s.flush=setTimeout(()=>finish(s),1000);
  }
  function maybeInterim(s) {
    if(s.wave&&active===s&&s.phase==="recording"&&!interimJob&&interimCount<limits.previewCount&&
       s.size-s.delivered>=(inline?128000:256000))void interim(s);
  }
  if(wave)wave.onclick=()=>{
    if(active?.phase!=="recording"||!active.interim)return;
    active.wave=true;status.textContent="Recording continues. Live draft text is on.";update();maybeInterim(active);
  };
  async function interim(s) {
    interimCount++;
    const end=Math.min(s.size,s.delivered+limits.previewBytes);
    const clip=join(s).slice(s.delivered,end); s.delivered=end;
    const ctrl=interimJob=new AbortController(), timer=setTimeout(()=>ctrl.abort(),18000);
    interimResult.textContent="Getting preview text from Groq…";update();
    try{
      const r=await fetch("/oxygen/pilot/mic-interim",{method:"POST",mode:"same-origin",credentials:"same-origin",
        redirect:"error",cache:"no-store",signal:ctrl.signal,body:clip,headers:{
          "Content-Type":"application/octet-stream","X-Oxygen-Pilot":"send-one-interim-recording",
          "X-Oxygen-Pilot-CSRF":csrf,"X-Oxygen-Language":s.language}});
      const d=await r.json();
      if(!r.ok||d.mode!=="mic-interim"||typeof d.text!=="string")throw Error();
      if(interimJob===ctrl&&active===s){
        s.previewText+=(s.previewText?" ":"")+d.text.trim();
        interimResult.textContent=updateDraft(s.previewText)==="added"?
          "Draft updated. Recording is not sent to Chat.":"Preview only: "+s.previewText;
      }
    }catch{
      if(interimJob===ctrl)interimResult.textContent="Preview text unavailable. A final transcript can still be requested after Stop.";
    }finally{
      clearTimeout(timer);if(interimJob===ctrl){interimJob=null;update();if(inline&&ready)send.click();}
    }
  }
  start.onclick=async()=>{
    if(active||ready||finalJob||sent)return;
    const Audio=window.AudioContext||window.webkitAudioContext;
    if(!window.isSecureContext||!Audio||!window.AudioWorkletNode||!navigator.mediaDevices?.getUserMedia){
      status.textContent="This browser cannot do secure microphone recording.";update();return;
    }
    if(inline)interimCount=0;
    const allowInterim=canPreview&&interimCount<limits.previewCount&&(inline||interimOpt?.checked===true);
    const field=draft();draftSlot=field?{field,base:field.value,applied:field.value}:null;
    const s=active={parts:[],size:0,phase:"starting",language:recordingLanguage(),
      interim:allowInterim,wave:inline,delivered:0,previewText:"",limit:limits.bytes};
    status.textContent="Allow microphone access when the browser asks.";update();
    s.startTimeout=setTimeout(()=>{if(active===s)reset("Microphone setup timed out. Nothing was sent.");},30000);
    try{
      s.ctx=new Audio();
      if(!s.ctx.audioWorklet||!Number.isFinite(s.ctx.sampleRate)||s.ctx.sampleRate<16000)throw Error("This browser cannot record the required audio format.");
      const resume=s.ctx.resume().then(()=>true,()=>false);
      const media=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1},video:false});
      if(active!==s){media.getTracks().forEach(track=>track.stop());return;}
      s.media=media;
      if(!(await resume))throw Error("Audio could not start.");
      if(active!==s)return;
      await s.ctx.audioWorklet.addModule("/mic-worklet.js");
      if(active!==s)return;
      s.node=new AudioWorkletNode(s.ctx,"oxygen-whisper-pcm",{numberOfInputs:1,numberOfOutputs:1});
      s.node.onprocessorerror=()=>{if(active===s)reset(inline ? "Recording stopped unexpectedly. No chat message was sent." : "Recording stopped unexpectedly.");};
      s.node.port.onmessage=({data})=>{
        if(active!==s)return;
        if(data==="flushed"){finish(s);return;}
        if(!(data instanceof ArrayBuffer)||data.byteLength!==10240)return;
        const remaining=s.limit-s.size;
        if(remaining>0){const part=new Uint8Array(data,0,Math.min(remaining,data.byteLength));s.parts.push(part);s.size+=part.length;}
        maybeInterim(s);
        if(s.size>=s.limit)finish(s);
      };
      const mute=s.ctx.createGain();mute.gain.value=0;
      s.ctx.createMediaStreamSource(media).connect(s.node).connect(mute).connect(s.ctx.destination);
      clearTimeout(s.startTimeout);s.phase="recording";status.textContent=inline?"Dictating with Groq…":s.interim?"Recording… tap the waveform to show draft text while you speak.":"Recording locally…";update();
      s.timer=setTimeout(stopping,limits.seconds*1000);
    }catch(e){if(active===s)reset(e.name==="NotAllowedError"?"Microphone permission was not granted. Nothing was sent.":"Microphone could not start. Nothing was sent.");}
  };
  stop.onclick=stopping;
  discard.onclick=()=>reset(inline?"Dictation canceled. No chat message was sent.":"Recording discarded.");
  send.onclick=async()=>{
    if(!ready||sent||finalJob||interimJob)return;
    const recording=ready;ready=null;if(!inline)sent=true;
    const ctrl=finalJob=new AbortController(), timer=setTimeout(()=>ctrl.abort(),22000);
    status.textContent=inline?"Finishing transcript…":"Sending this recording to Groq for a final transcript…";update();
    try{
      const r=await fetch("/oxygen/pilot/mic-final",{method:"POST",mode:"same-origin",credentials:"same-origin",
        redirect:"error",cache:"no-store",signal:ctrl.signal,body:recording.bytes,headers:{
          "Content-Type":"application/octet-stream","X-Oxygen-Pilot":"send-one-mic-recording",
          "X-Oxygen-Pilot-CSRF":csrf,"X-Oxygen-Language":recording.language}});
      const d=await r.json();
      if(finalJob!==ctrl)return;
      if(!r.ok||d.mode!=="mic-final"||d.model!=="whisper-large-v3"||typeof d.text!=="string")throw Error(d.error||"No transcript received.");
      final=d.text;$("mic-result").textContent=final;
      const applied=recording.live?updateDraft(final):"unavailable";
      if(applied==="added"){
        final="";draftSlot=null;status.textContent=inline?"Dictation added to draft.":"Final transcript replaced the preview. Nothing was sent to Chat.";
      }else if(inline) {
        // Never silently truncate or send a transcript. If only our interim
        // draft was applied, roll it back before displaying the full final.
        if(applied==="overflow" && draftSlot.field.value!==draftSlot.base){
          draftSlot.field.value=draftSlot.base;
          draftSlot.field.dispatchEvent(new Event("input",{bubbles:true}));
        }
        $("mic-result").textContent="";
        const reason=applied==="overflow"
          ? "Dictation would exceed the "+draftSlot.field.maxLength+"-character limit. Original draft kept."
          : applied==="edited"?"Draft edits kept.":"Dictation was not added to the draft.";
        status.textContent=reason+" Copy transcript: "+final;
        draftSlot=null;
      }else status.textContent="Final transcript received. Nothing was sent to Chat.";
    }catch(e){if(finalJob===ctrl)status.textContent=e.name==="AbortError"?"The transcript request timed out. It will not be retried automatically.":(e.message||"The recording did not complete.");}
    finally{
      clearTimeout(timer);
      if(finalJob===ctrl) {
        finalJob=null;
        if(inline)draftSlot=null;
        update();
        if(inline)document.dispatchEvent(new Event("oxygen-mic-draft-added"));
      }
    }
  };
  add.onclick=()=>{
    const field=draft();
    const next=field.value+(field.value?" ":"")+final;
    if(!final||next.length>field.maxLength){status.textContent="The transcript would exceed the Chat test message limit.";return;}
    field.value=next;field.dispatchEvent(new Event("input"));field.focus();final="";update();
    status.textContent="Added to the draft. Nothing was sent to Chat.";
    document.dispatchEvent(new Event("oxygen-mic-draft-added"));
  };
  window.addEventListener("pagehide",()=>reset(""),{once:true});
  document.addEventListener("oxygen-mic-ready",({detail})=>{
    if(typeof detail.csrf!=="string")return;
    csrf=detail.csrf;
    const conf=detail.limits;
    if(detail.interim===true&&conf?.seconds===60&&conf.bytes===60*32000&&
       conf.previewBytes===384000&&conf.previewCount===7) limits=conf;
    canPreview=limits.previewCount>0&&(inline||!!interimOpt)&&!!interimResult;
    if(interimOpt){interimOpt.checked=false;$("mic-interim-option").hidden=!canPreview;}
    for(const id of detail.languages){if(!names[id])continue;const opt=document.createElement("option");opt.value=id;opt.textContent=names[id];lang.append(opt);}
    if(inline&&detail.languages.includes("auto"))lang.value="auto";
    else if(detail.languages.includes("ta"))lang.value="ta";
    if(!inline)$("live-mic-section").hidden=false;update();
  },{once:true});
})();
