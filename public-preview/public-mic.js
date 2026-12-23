"use strict";
(() => {
  const id = name => document.getElementById(name), mic=id("dictate"), field=id("prompt"),
    box=id("public-mic"), status=id("public-mic-status"), composer=id("composer"),
    cancel=id("public-mic-cancel"), stop=id("public-mic-stop"), wave=id("public-mic-wave"),
    transcript=id("public-mic-transcript"), consent=id("public-mic-consent"),
    announcer=id("public-mic-announcer");
  if (!mic || !box || !field || !document.currentScript) return;
  const frontend = "https://oxygen-before-login-public.onrender.com",
    api = "https://oxygen-public-text-api.onrender.com/v1/mic",
    worklet = new URL("public-mic-worklet.js", document.currentScript.src);
  const mode=document.body.dataset.publicMicMode;
  if(!["final","draft"].includes(mode))return;
  const pcmMax=1920000, pcmMin=9600, duration=60000, firstDraftBytes=81920,
    nextDraftBytes=192000, draftLimit=4, speechWait=18000;
  if (location.origin !== frontend || worklet.origin !== frontend) return;
  const Audio = window.AudioContext || window.webkitAudioContext;
  let session = null;

  const consentText=id("public-mic-consent-text");
  consentText.textContent=mode==="draft"
    ?"Stop sends the recording to Groq. Live draft sends short clips to Groq only if you enable it."
    :"Stop sends the recording to Groq.";
  id("public-mic-consent-short").textContent=mode==="draft"
    ?"Stop or optional live draft sends audio to Groq."
    :"Stop sends the recording to Groq.";
  for(const control of [mic,stop,wave])control.setAttribute("aria-describedby",consentText.id);
  function feedback(message, routine=false) {
    status.textContent=routine?"":message;
    // This separate live region is not inside the hideable recording panel.
    announcer.textContent=message;
  }
  const baseControls=controls;
  controls=()=>{baseControls();if(session)id("send").disabled=true;};
  function render(phase, message="", routine=false) {
    const busy=phase!=="idle";
    box.hidden=!(busy||(!routine&&message)||!id("public-mic-result").hidden);
    box.dataset.phase=phase;
    consent.hidden=!["starting","recording","capped"].includes(phase);
    composer.classList.toggle("public-mic-busy",busy);
    controls();
    id("public-mic-controls").hidden=!busy;
    stop.disabled=!["recording","capped"].includes(phase);
    wave.hidden=phase!=="recording";
    wave.disabled=wave.hidden||mode!=="draft"||Boolean(session?.drafts>=draftLimit);
    wave.setAttribute("aria-pressed",String(Boolean(session?.live)));
    wave.title=mode==="final"?"Recording":session?.live?"Turn off live draft":"Enable live draft";
    wave.setAttribute("aria-label",wave.title);
    stop.setAttribute("aria-label",phase==="capped"?"Transcribe recording":"Stop and transcribe");
    stop.title=stop.getAttribute("aria-label");
    mic.setAttribute("aria-pressed",String(["starting","recording","stopping"].includes(phase)));
    feedback(message,routine);
  }
  function clearResult() {
    transcript.value="";
    id("public-mic-result").hidden=true;
  }
  function release(s) {
    clearTimeout(s.setupTimer);
    clearTimeout(s.recordTimer);
    clearTimeout(s.flushTimer);
    const node=s.node, ctx=s.ctx;
    if(s.media)s.media.getTracks().forEach(track=>track.stop());
    if(node){node.port.onmessage=null;node.disconnect();}
    if(ctx&&ctx.state!=="closed")void ctx.close().catch(()=>{});
    s.media=s.ctx=s.node=null;
  }
  function revertInterim(s) {
    if(!s.edited && field.value===s.applied && s.applied!==s.base) {
      s.writing=true;
      field.value=s.base;
      field.dispatchEvent(new Event("input",{bubbles:true}));
      s.writing=false;
    }
  }
  function end(s, message, focus=true, routine=false) {
    if (session!==s) return;
    session=null;
    clearTimeout(s.holdTimer);
    clearTimeout(s.networkTimer);
    release(s);s.ctrl.abort();s.draftCtrl?.abort();
    s.parts.length=0;
    render("idle",message,routine);
    if(focus)mic.focus({preventScroll:true});
  }
  function applyTranscript(s, text) {
    const next=s.base+(s.base&&!/\s$/.test(s.base)?" ":"")+text;
    const changed=s.edited||field.value!==s.applied;
    if(changed || next.length>field.maxLength && field.maxLength>=0) {
      transcript.value=text;
      id("public-mic-result").hidden=false;
      end(s,changed
        ?"Your edits were kept. Copy the transcript below."
        :"Dictation would exceed the "+field.maxLength+"-character draft limit. Copy the transcript below.");
      if(!changed)revertInterim(s);
      return;
    }
    end(s,"Dictation added. Review the draft before sending.",false,true);
    field.value=next;
    field.dispatchEvent(new Event("input",{bubbles:true}));
    field.focus({preventScroll:true});
  }
  function audio(s, from, end) {
    const bytes=new Uint8Array(end-from);
    let offset=0,copied=0;
    for (const part of s.parts) {
      const first=Math.max(from-offset,0),last=Math.min(end-offset,part.length);
      if(last>first){bytes.set(part.subarray(first,last),copied);copied+=last-first;}
      offset+=part.length;
      if(offset>=end)break;
    }
    return bytes;
  }
  const postSpeech=(url, bytes, signal)=>fetch(url,{method:"POST",mode:"cors",credentials:"omit",redirect:"error",
    cache:"no-store",referrerPolicy:"no-referrer",
    headers:{"Content-Type":"application/octet-stream"},body:bytes,signal});
  async function draft(s) {
    if(session!==s||s.phase!=="recording"||!s.live||s.cursor===null||s.draftCtrl||s.drafts>=draftLimit)return;
    // Show the first words sooner, without sending anything captured before opt-in.
    // Subsequent requests still use the longer chunks and original request cap.
    const size=s.drafts===0?firstDraftBytes:nextDraftBytes;
    if(s.size-s.cursor<size)return;
    const bytes=audio(s,s.cursor,s.cursor+size);s.cursor+=size;
    s.drafts++;s.sentAudio=true;
    const ctrl=s.draftCtrl=new AbortController(), timer=setTimeout(()=>ctrl.abort(),speechWait);
    render("recording","Processing live draft… You can keep speaking.",true);
    try {
      const response=await postSpeech(api+"-draft",bytes,ctrl.signal);
      if(session!==s||s.phase!=="recording"||s.draftCtrl!==ctrl)return;
      if(!response.ok) {
        if(response.status!==429)render("recording","Live draft unavailable. Stop for the final transcript.");
        if(response.status===429) {
          s.live=false;s.drafts=draftLimit;
          render("recording","Live draft limit reached. Stop can still request the final transcript.");
        }
        return;
      }
      const data=await response.json();
      if(session!==s||s.phase!=="recording"||s.draftCtrl!==ctrl)return;
      if(typeof data.text!=="string"||!data.text.trim()||data.text.length>4000){
        render("recording","No words recognized in this live clip. Stop for the final transcript.");
        return;
      }
      const combined=s.interim+(s.interim?" ":"")+data.text.trim();
      if(combined.length>field.maxLength && field.maxLength>=0){
        render("recording","Live draft won’t fit in the message box. Stop for the final transcript.");
        return;
      }
      s.interim=combined;
      const next=s.base+(s.base&&!/\s$/.test(s.base)?" ":"")+combined;
      if(s.edited||field.value!==s.applied){
        render("recording","Your edits were kept. Stop to review the final transcript separately.");
        return;
      }
      if(next.length>field.maxLength && field.maxLength>=0){
        render("recording","Live draft won’t fit in the message box. Stop for the final transcript.");
        return;
      }
      s.writing=true;field.value=s.applied=next;
      field.dispatchEvent(new Event("input",{bubbles:true}));
      s.writing=false;
      render("recording",s.drafts<draftLimit?"Live draft updated. Still recording.":"Live draft limit reached. Stop for the final transcript.",s.drafts<draftLimit);
    }catch{
      if(session===s&&s.phase==="recording"&&s.draftCtrl===ctrl)
        render("recording","Live draft unavailable. Stop for the final transcript.");
    }finally{
      clearTimeout(timer);
      if(s.draftCtrl===ctrl){s.draftCtrl=null;}
    }
  }
  async function transcribe(s) {
    if(session!==s||s.phase==="transcribing")return;
    clearTimeout(s.holdTimer);
    if(s.size<pcmMin){end(s,"That recording was too short. No audio was sent.");return;}
    const bytes=audio(s,0,s.size);
    s.parts.length=0;
    s.phase="transcribing";
    render("transcribing","Transcribing…",true);
    cancel.focus({preventScroll:true});
    s.networkTimer=setTimeout(()=>s.ctrl.abort(),speechWait);
    try{
      s.sentAudio=true;
      const response=await postSpeech(api,bytes,s.ctrl.signal);
      if(session!==s)return;
      if(response.status===429){
        revertInterim(s);
        end(s,"Dictation is temporarily limited. Your typed draft was kept. "+publicPreviewLimitHint(response));
        return;
      }
      if(!response.ok)throw Error();
      const data=await response.json();
      if(session!==s)return;
      if(typeof data.text!=="string" || !data.text.trim() || data.text.length>4000)throw Error();
      applyTranscript(s,data.text.trim());
    }catch{
      if(session===s){
        revertInterim(s);
        end(s,s.ctrl.signal.aborted
          ?"Transcription timed out. Your draft was kept."
          :"Could not transcribe this recording. Your draft was kept.");
      }
    }
  }
  function finishCapture(s) {
    if(session!==s||s.phase!=="stopping")return;
    release(s);
    if(!s.atCap){void transcribe(s);return;}
    if(s.size<pcmMin){end(s,"No usable audio was recorded.");return;}
    s.phase="capped";
    render("capped","60-second limit reached. Transcribe this recording or cancel.");
    stop.focus({preventScroll:true});
    s.holdTimer=setTimeout(()=>{
      revertInterim(s);
      end(s,s.sentAudio?"Recording discarded. Audio already sent cannot be recalled.":"Recording discarded. No audio was sent.",true,true);
    },20000);
  }
  function stopCapture(s, atCap=false) {
    if(session!==s||s.phase!=="recording")return;
    s.phase="stopping";
    s.atCap=atCap;
    s.draftCtrl?.abort();s.draftCtrl=null;
    clearTimeout(s.recordTimer);
    render("stopping","Finishing the recording…",true);
    s.node.port.postMessage("flush");
    s.flushTimer=setTimeout(()=>finishCapture(s),1000);
  }
  async function capture(s) {
    if(session!==s)return;
    s.phase="starting";render("starting","Allow microphone access when your browser asks.",true);
    cancel.focus({preventScroll:true});
    s.setupTimer=setTimeout(()=>end(s,"Microphone setup timed out. No audio was sent."),20000);
    try{
      s.ctx=new Audio();
      if(!s.ctx.audioWorklet||!Number.isFinite(s.ctx.sampleRate)||s.ctx.sampleRate<16000)throw Error();
      const resumed=s.ctx.resume().then(()=>true,()=>false);
      const stream=await navigator.mediaDevices.getUserMedia({audio:{channelCount:1},video:false});
      if(session!==s){stream.getTracks().forEach(t=>t.stop());return;}
      s.media=stream;
      for(const t of stream.getAudioTracks())t.addEventListener("ended",()=>{
        if(session===s&&s.media){revertInterim(s);end(s,"Microphone disconnected. "+(s.sentAudio?"Audio already sent cannot be recalled.":"No audio was sent."));}
      },{once:true});
      if(!(await resumed))throw Error();
      if(session!==s)return;
      await s.ctx.audioWorklet.addModule(worklet.href);
      if(session!==s)return;
      const node=s.node=new AudioWorkletNode(s.ctx,"oxygen-whisper-pcm-v2",{numberOfInputs:1,numberOfOutputs:1});
      node.onprocessorerror=()=>{if(session===s){revertInterim(s);end(s,"Microphone stopped unexpectedly. "+(s.sentAudio?"Audio already sent cannot be recalled.":"No audio was sent."));}};
      node.port.onmessage=({data})=>{
        if(session!==s||!["recording","stopping"].includes(s.phase))return;
        if(data==="flushed"){finishCapture(s);return;}
        if(data?.type==="draft-boundary"){
          // Messages arrive in worklet order. Only a matching, current opt-in
          // authorizes draft bytes, including when toggled off and on rapidly.
          if(s.phase==="recording" && s.live && s.cursor===null && data.epoch===s.epoch &&
             Number.isSafeInteger(data.offset) && data.offset%2===0 &&
             data.offset>=s.size && data.offset<=s.size+10240) s.cursor=data.offset;
          return;
        }
        if(!(data instanceof ArrayBuffer)||data.byteLength===0||data.byteLength>10240||data.byteLength%2 ||
           (s.phase==="recording" && data.byteLength!==10240))return;
        const count=Math.min(pcmMax-s.size,data.byteLength);
        if(count>0){
          s.parts.push(new Uint8Array(data,0,count));s.size+=count;
        }
        if(s.size>=pcmMax&&s.phase==="recording")stopCapture(s,true);
        else void draft(s);
      };
      const mute=s.ctx.createGain();mute.gain.value=0;
      s.ctx.createMediaStreamSource(stream).connect(node).connect(mute).connect(s.ctx.destination);
      clearTimeout(s.setupTimer);
      s.phase="recording";
      render("recording",mode==="draft"
        ?"Recording here. Tap the waveform to send short clips to Groq, or press Stop for the final transcript."
        :"Recording here. Press Stop to send for transcription.",true);
      s.recordTimer=setTimeout(()=>stopCapture(s,true),duration);
    }catch(e){
      if(session===s)end(s,e.name==="NotAllowedError"
        ?"Microphone permission was not granted. No audio was sent."
        :e.name==="NotFoundError"
          ?"No microphone was found. Connect one or type your message. No audio was sent."
          :e.name==="NotReadableError"||e.name==="AbortError"
            ?"The microphone is unavailable. Check your input device or close another app using it. No audio was sent."
            :"Microphone could not start in this browser. You can still type. No audio was sent.");
    }
  }
  mic.disabled=false;
  mic.title="Start dictation";mic.setAttribute("aria-label","Start dictation");
  mic.addEventListener("click",event=>{
    event.preventDefault();event.stopImmediatePropagation();
    if(session)return;
    clearResult();
    if(!window.isSecureContext||!Audio||!window.AudioWorkletNode||!navigator.mediaDevices?.getUserMedia){
      render("idle","Secure microphone recording is unavailable. You can still type.");return;
    }
    const s=session={phase:"starting",ctrl:new AbortController(),base:field.value,applied:field.value,edited:false,writing:false,parts:[],size:0,
      live:false,epoch:0,drafts:0,cursor:null,interim:"",sentAudio:false,draftCtrl:null};
    void capture(s);
  },true);
  cancel.onclick=()=>{
    if(!session)return;
    const s=session;
    revertInterim(s);
    end(s,s.sentAudio?"Dictation canceled. Audio already sent cannot be recalled.":"Dictation canceled. No audio was sent.",true,true);
  };
  wave.onclick=()=>{
    const s=session;
    if(mode!=="draft"||s?.phase!=="recording"||s.drafts>=draftLimit)return;
    s.live=!s.live;
    s.cursor=null;
    ++s.epoch;
    if(s.live)s.node.port.postMessage({type:"draft-boundary",epoch:s.epoch});
    else {s.draftCtrl?.abort();s.draftCtrl=null;}
    render("recording",s.live
      ?"Live draft is on. Keep speaking while Oxygen collects the first clip to send to Groq."
      :"Live draft is off. No more clips will be sent before Stop.",true);
  };
  stop.onclick=()=>{
    if(session?.phase==="capped")void transcribe(session);
    else if(session?.phase==="recording")stopCapture(session);
  };
  id("public-mic-copy").onclick=async()=>{
    const text=transcript.value;
    if(!text)return;
    try{
      if(!navigator.clipboard?.writeText)throw Error();
      await navigator.clipboard.writeText(text);
      if (transcript.value===text) feedback("Transcript copied.",true);
    }catch{
      if(transcript.value===text){transcript.focus();transcript.select();feedback("Use your browser’s Copy command on the selected transcript.");}
    }
  };
  field.addEventListener("input",()=>{if(session&&!session.writing)session.edited=true;});
  box.addEventListener("keydown",event=>{
    if(event.key!=="Escape"||!session)return;
    event.preventDefault();event.stopPropagation();
    cancel.click();
  });
  const send = sendMessage;
  sendMessage=(text)=>{
    if(session){feedback("Finish or cancel dictation before sending Chat.");return;}
    return send(text);
  };
  function clear() {
    clearResult();
    if(session){revertInterim(session);end(session,"",false);}
    else render("idle");
  }
  const clearChat=clearGuestChat;
  clearGuestChat=()=>{clear();return clearChat();};
  const chat=id("chat");
  if(chat)new MutationObserver(()=>{if(chat.hidden)clear();}).observe(chat,{attributes:true,attributeFilter:["hidden"]});
  window.addEventListener("hashchange",()=>{if(session)clear();});
  window.addEventListener("pagehide",()=>{clear();});
})();
