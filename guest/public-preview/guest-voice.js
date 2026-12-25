"use strict";
// Explicit, visible, half-duplex guest conversation. No background capture,
// account history, automatic paid fallback, or simultaneous playback/capture.
(() => {
  const trigger=document.getElementById("voice"), input=window.oxygenGuestVoiceInput;
  if(!trigger||!input||!document.body.dataset.guestAuth||!input.available())return;
  const create=(tag,text,cls)=>{const e=document.createElement(tag);if(text)e.textContent=text;if(cls)e.className=cls;return e;};
  const dlg=create("dialog"), title=create("h2","Voice in ChatTPG");
  const info=create("p",guestVoicePrivacyText()+" No background recording.");
  dlg.id="guest-voice";title.id="guest-voice-title";info.id="guest-voice-privacy";dlg.setAttribute("aria-labelledby",title.id);
  const status=create("p"), heard=create("p"), reply=create("p"), replyLimit=create("p"), readLabel=create("label"), read=create("input"), actions=create("div","","dialog-actions");
  status.id="guest-voice-status";status.setAttribute("role","status");
  heard.id="guest-voice-heard";reply.id="guest-voice-reply";reply.setAttribute("aria-live","polite");
  replyLimit.id="guest-voice-reply-limit";replyLimit.setAttribute("aria-live","polite");
  read.type="checkbox";read.id="guest-voice-read";readLabel.append(read,document.createTextNode(" Read replies with a device voice"));
  const talk=create("button","Tap to talk","pill primary"), mute=create("button","Mute","pill"), leave=create("button","End","pill");
  talk.type=mute.type=leave.type="button";talk.id="guest-voice-talk";mute.id="guest-voice-mute";leave.id="guest-voice-end";talk.setAttribute("aria-describedby",info.id);
  const dismiss=create("button","×","icon-button");dismiss.type="button";dismiss.id="guest-voice-close";dismiss.setAttribute("aria-label","Close Voice");dismiss.title="Close Voice";
  actions.append(talk,mute,leave);dlg.append(title,dismiss,info,heard,reply,replyLimit,status,readLabel,actions);document.body.append(dlg);
  let generation=0, phase="ready", history=[], pending=null, requestTimer=0, resumeTimer=0, sessionTimer=0, playTimer=0, utterance=null;
  let active=false, turns=0;
  const voice=()=>window.speechSynthesis?.getVoices().find(v=>v.localService && v.default)||
    window.speechSynthesis?.getVoices().find(v=>v.localService);
  const syncSpeech=()=>{const can=typeof window.SpeechSynthesisUtterance==="function"&&Boolean(voice());readLabel.hidden=!can;if(!can)read.checked=false;};
  const quiet=()=>{clearTimeout(playTimer);const old=utterance;utterance=null;if(old)window.speechSynthesis?.cancel();};
  const state=(p,note="")=>{
    phase=p;dlg.dataset.phase=p;status.textContent=note;
    talk.textContent=p==="recording"?"Finish & reply":p==="waiting"?"Waiting for reply…":p==="transcribing"?"Transcribing…":p==="starting"?"Starting…":p==="stopping"?"Finishing…":p==="playing"?"Speak now":p==="rearming"?"Speak now":p==="paused"?"Resume":"Tap to talk";
    talk.disabled=!input.available()||!["ready","paused","recording","playing","rearming"].includes(p);
    mute.hidden=!active;
  };
  function stopCurrent(){
    generation++;active=false;clearTimeout(resumeTimer);clearTimeout(sessionTimer);clearTimeout(requestTimer);
    input.cancel();pending?.abort();pending=null;quiet();
  }
  function pause(note){stopCurrent();state("paused",note);}
  function cleanup(){
    stopCurrent();history=[];turns=0;read.checked=false;
    heard.textContent=reply.textContent=replyLimit.textContent=status.textContent="";state("ready");
  }
  function close(){cleanup();if(dlg.open)dlg.close();}
  dlg.addEventListener("cancel",e=>{e.preventDefault();close();});leave.onclick=dismiss.onclick=close;
  dlg.addEventListener("close",()=>{if(!dlg.open)cleanup();});
  window.addEventListener("pagehide",close);window.addEventListener("hashchange",close);
  document.addEventListener("visibilitychange",()=>{if(document.hidden&&dlg.open)close();});
  window.speechSynthesis?.addEventListener?.("voiceschanged",syncSpeech);
  function rearm(g) {
    if(!active||g!==generation||!dlg.open||document.hidden)return;
    if(turns>=4){pause("Four voice turns completed. Resume when ready.");return;}
    state("rearming","Ready for your next turn.");
    resumeTimer=setTimeout(()=>{if(active&&g===generation&&dlg.open&&!document.hidden)capture();},400);
  }
  function speak(data,g){
    const local=voice();
    if(!read.checked||!local){rearm(g);return;}
    quiet();state("playing","Speaking. Microphone is off.");
    const u=new SpeechSynthesisUtterance(data);utterance=u;u.voice=local;
    u.onend=()=>{if(utterance===u&&g===generation){utterance=null;clearTimeout(playTimer);rearm(g);}};
    u.onerror=()=>{if(utterance===u&&g===generation){utterance=null;pause("Device voice unavailable. Reply shown as text.");}};
    playTimer=setTimeout(()=>{if(utterance===u&&g===generation)pause("Playback timed out. Reply shown as text.");},60000);
    try{window.speechSynthesis.speak(u);}catch{pause("Device voice unavailable. Reply shown as text.");}
  }
  read.onchange=()=>{if(!read.checked&&phase==="playing"){quiet();rearm(generation);}};
  async function send(text,g){
    if(!active||g!==generation||!dlg.open||document.hidden)return;
    heard.textContent=text;
    if(Array.from(text).length>500){pause("That turn is too long. Try a shorter question.");return;}
    const ctrl=pending=new AbortController();state("waiting","");requestTimer=setTimeout(()=>ctrl.abort(),43000);
    try{
      const ctx=history.slice(-4),bytes=s=>new TextEncoder().encode(s).length;
      while(ctx.length && bytes(text)+ctx.reduce((n,x)=>n+bytes(x.content),0)>5000)ctx.splice(0,2);
      const res=await fetch("/v1/text",{method:"POST",mode:"same-origin",credentials:"omit",redirect:"error",cache:"no-store",referrerPolicy:"origin",
        headers:{"Content-Type":"application/json"},body:JSON.stringify({message:text,context:ctx}),signal:ctrl.signal});
      if(!active||!dlg.open||g!==generation)return;
      if(!res.ok){pause(res.status===429?"Voice is temporarily limited. Try again later.":"Voice reply unavailable. Try again later.");return;}
      const data=await res.json();if(!active||!dlg.open||g!==generation)return;
      if(typeof data?.reply!=="string"||!data.reply.trim()||data.reply.length>6000)throw Error();
      reply.textContent=data.reply;
      replyLimit.textContent=data.truncated===true?"Reply reached the guest response limit. Ask to continue.":"";
      history=ctx.concat([{role:"user",content:text},{role:"assistant",content:Array.from(data.reply).slice(0,900).join("")}]).slice(-4);
      turns++;speak(data.reply,g);
    }catch{if(g===generation&&dlg.open)pause("Voice reply unavailable. Try again later.");}
    finally{if(pending===ctrl){pending=null;clearTimeout(requestTimer);}}
  }
  function capture(){
    if(!active||!dlg.open||document.hidden)return;
    clearTimeout(resumeTimer);quiet();const g=++generation;
    if(!input.start({autoStop:true,
      state(p){if(g===generation&&active&&dlg.open)state(p,p==="recording"?"Listening…":"");},
      finish(text,msg){if(g!==generation||!active||!dlg.open)return;if(text)void send(text,g);else pause(msg||"No speech recognized. Try again.");}
    }))pause("Microphone unavailable. Finish other dictation first.");
  }
  trigger.disabled=false;trigger.title="Start Voice";trigger.setAttribute("aria-label","Start Voice");trigger.setAttribute("aria-haspopup","dialog");
  trigger.onclick=()=>{
    if(dlg.open)return;cleanup();syncSpeech();read.checked=!readLabel.hidden;state("ready");dlg.showModal();talk.focus();
  };
  talk.onclick=()=>{
    if(!dlg.open)return;
    if(phase==="recording"){input.stop();return;}
    if(phase==="playing"||phase==="rearming"){capture();return;}
    if(!["ready","paused"].includes(phase))return;
    active=true;turns=0;sessionTimer=setTimeout(()=>pause("Voice session paused after five minutes."),300000);capture();
  };
  mute.onclick=()=>pause("Microphone muted.");
})();
