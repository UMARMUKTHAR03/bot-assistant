"use strict";
// A guest turn uses the same bounded guest transcriber and text endpoint as chat.
// No account, background listener, auto-rearm, session storage or cloud TTS.
(() => {
  const trigger=document.getElementById("voice"), input=window.oxygenGuestVoiceInput;
  if(!trigger||!input||!document.body.dataset.guestAuth)return;
  const create=(tag,text,cls)=>{const e=document.createElement(tag);if(text)e.textContent=text;if(cls)e.className=cls;return e;};
  const dlg=create("dialog"), title=create("h2","Voice in Oxygen"), info=create("p","Speak one turn at a time. Finish & reply sends the recording to Groq for transcription, then sends the text and recent voice turns for a reply.");
  dlg.id="guest-voice";title.id="guest-voice-title";info.id="guest-voice-privacy";dlg.setAttribute("aria-labelledby",title.id);
  const status=create("p"), heard=create("p"), reply=create("p"), readLabel=create("label"), read=create("input"), actions=create("div","","dialog-actions");
  status.id="guest-voice-status";status.setAttribute("role","status");
  heard.id="guest-voice-heard";reply.id="guest-voice-reply";reply.setAttribute("aria-live","polite");
  read.type="checkbox";readLabel.append(read,document.createTextNode(" Read replies with a device voice"));
  const talk=create("button","Tap to talk","pill primary"), leave=create("button","End","pill");
  talk.type=leave.type="button";talk.id="guest-voice-talk";leave.id="guest-voice-end";talk.setAttribute("aria-describedby",info.id);
  actions.append(talk,leave);dlg.append(title,info,heard,reply,status,readLabel,actions);document.body.append(dlg);
  let generation=0, phase="ready", history=[], pending=null, timer=0, utterance=null;
  const voice=()=>window.speechSynthesis?.getVoices().find(v=>v.localService && v.default)||
    window.speechSynthesis?.getVoices().find(v=>v.localService);
  const syncSpeech=()=>{const can=typeof window.SpeechSynthesisUtterance==="function"&&Boolean(voice());readLabel.hidden=!can;if(!can)read.checked=false;};
  const quiet=()=>{if(utterance)window.speechSynthesis?.cancel();utterance=null;};
  const state=(p,note="")=>{
    phase=p;status.textContent=note;
    talk.textContent=p==="recording"||p==="capped"?"Finish & reply":p==="waiting"?"Waiting for reply…":p==="transcribing"?"Transcribing…":p==="starting"?"Starting…":p==="stopping"?"Finishing…":"Tap to talk";
    talk.disabled=!input.available()||!["ready","recording","capped"].includes(p);
  };
  const cleanup=()=>{
    generation++;input.cancel();pending?.abort();pending=null;clearTimeout(timer);quiet();history=[];read.checked=false;
    heard.textContent=reply.textContent=status.textContent="";phase="ready";
  };
  const close=()=>{cleanup();if(dlg.open)dlg.close();};
  dlg.addEventListener("cancel",e=>{e.preventDefault();close();});leave.onclick=close;
  dlg.addEventListener("close",()=>{if(!dlg.open)cleanup();});
  window.addEventListener("pagehide",close);window.addEventListener("hashchange",close);
  window.speechSynthesis?.addEventListener?.("voiceschanged",syncSpeech);
  read.onchange=()=>{if(!read.checked)quiet();};
  const send=async(text,g)=>{
    if(g!==generation||!dlg.open)return;
    heard.textContent=text;
    if(Array.from(text).length>500){state("ready","That turn is too long. Try a shorter question.");return;}
    const ctrl=pending=new AbortController();state("waiting","");timer=setTimeout(()=>ctrl.abort(),43000);
    try{
      const ctx=history.slice(-4),bytes=s=>new TextEncoder().encode(s).length;
      while(ctx.length && bytes(text)+ctx.reduce((n,x)=>n+bytes(x.content),0)>5000)ctx.splice(0,2);
      const res=await fetch("/v1/text",{method:"POST",mode:"same-origin",credentials:"omit",redirect:"error",cache:"no-store",referrerPolicy:"origin",
        headers:{"Content-Type":"application/json"},body:JSON.stringify({message:text,context:ctx}),signal:ctrl.signal});
      if(!dlg.open||g!==generation)return;
      if(!res.ok){state("ready",res.status===429?"Voice is temporarily limited. Try again later.":"Voice reply unavailable. Try again later.");return;}
      const data=await res.json();if(!dlg.open||g!==generation)return;
      if(typeof data?.reply!=="string"||!data.reply.trim()||data.reply.length>6000)throw Error();
      reply.textContent=data.reply;
      history=ctx.concat([{role:"user",content:text},{role:"assistant",content:Array.from(data.reply).slice(0,900).join("")}]).slice(-4);
      state("ready","");
      if(read.checked && voice()){
        quiet();utterance=new SpeechSynthesisUtterance(data.reply);utterance.voice=voice();window.speechSynthesis.speak(utterance);
      }
    }catch{if(g===generation&&dlg.open)state("ready","Voice reply unavailable. Try again later.");}
    finally{if(pending===ctrl){pending=null;clearTimeout(timer);}}
  };
  trigger.disabled=false;trigger.title="Start Voice";trigger.setAttribute("aria-label","Start Voice");trigger.setAttribute("aria-haspopup","dialog");
  trigger.onclick=()=>{
    if(dlg.open)return;cleanup();syncSpeech();state("ready",input.available()?"":"Microphone input is unavailable in this browser.");
    dlg.showModal();(talk.disabled?leave:talk).focus();
  };
  talk.onclick=()=>{
    if(!dlg.open)return;
    if(phase==="recording"||phase==="capped"){input.stop();return;}
    if(phase!=="ready")return;
    quiet();const g=++generation;heard.textContent=reply.textContent="";
    if(!input.start({
      state(p){if(g===generation&&dlg.open)state(p,p==="recording"?"Listening":p==="capped"?"Recording limit reached.":"");},
      finish(text,msg){if(g!==generation||!dlg.open)return;if(text)void send(text,g);else state("ready",msg||"");}
    }))state("ready","Microphone unavailable. Finish other dictation first.");
  };
})();
