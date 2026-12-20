"use strict";
(() => {
  const $=id=>document.getElementById(id), path="/oxygen/pilot/";
  const allow=$("allow"), select=$("chat-sample"), state=$("status");
  const typed=$("typed-message"), allowTyped=$("allow-typed");
  let samples=null, active=null, speaking=false;
  allow.checked=false;
  allowTyped.checked=false;
  function update(){
    $("test-chat").disabled=!samples || !allow.checked || !!active || speaking;
    $("test-typed").disabled=!samples?.typedChat || !allowTyped.checked || !typed.value.trim() || !!active || speaking;
    $("stop-chat").disabled=!active;
    $("test-speech").disabled=!samples?.speech.includes("public-ta-pesu-cc0") || !allow.checked || !!active || speaking;
  }
  function send(op,data,signal){
    const headers={"Content-Type":"application/json","X-Oxygen-Pilot":op==="typed-chat"?"typed-test-message":"public-samples"};
    if(typeof samples?.csrf==="string")headers["X-Oxygen-Pilot-CSRF"]=samples.csrf;
    return fetch(path+op,{method:"POST",credentials:"same-origin",mode:"same-origin",cache:"no-store",
      redirect:"error",signal,headers,body:JSON.stringify(data)});
  }
  async function stop(){
    const turn=active;if(!turn)return;
    active=null;update();state.textContent="Stopped.";
    const timer=setTimeout(()=>turn.ctrl.abort(),1500);
    try{await send("cancel",{id:turn.id})}catch{}finally{clearTimeout(timer);turn.ctrl.abort();}
  }
  $("stop-chat").onclick=stop;
  allow.onchange=()=>{if(!allow.checked && active && !active.typed)void stop();update();};
  allowTyped.onchange=()=>{if(!allowTyped.checked && active?.typed)void stop();update();};
  typed.oninput=()=>{allowTyped.checked=false;update();};
  $("test-chat").onclick=()=>runChat(false);
  $("test-typed").onclick=()=>runChat(true);
  async function runChat(isTyped){
    const message=typed.value.trim();
    if(active||speaking||(isTyped ? (!samples?.typedChat||!allowTyped.checked||!message) : (!allow.checked||!samples?.chat[select.value])))return;
    const turn=active={id:crypto.randomUUID(),ctrl:new AbortController(),typed:isTyped};
    const area=$("chat-result");area.textContent="";state.textContent=isTyped?"Sending your test message…":"Sending fixed public chat sample…";update();
    let reader;
    const timeout=setTimeout(()=>turn.ctrl.abort(),42000);
    try{
      const r=await (isTyped?send("typed-chat",{id:turn.id,message},turn.ctrl.signal)
                            :send("chat",{id:turn.id,sample:select.value},turn.ctrl.signal));
      if(!r.ok)throw Error((await r.json()).error || "No completed sample.");
      if(!r.body||!r.headers.get("Content-Type")?.startsWith("application/x-ndjson"))throw Error("Invalid sample response.");
      reader=r.body.getReader();
      const decoder=new TextDecoder("utf-8",{fatal:true});
      let pending="", text="", final=false, wire=0;
      for(;;){
        const {value,done}=await reader.read();
        if(active!==turn)return;
        wire+=value?.byteLength||0;if(wire>131072)throw Error("Sample exceeded its limit.");
        pending+=decoder.decode(value,{stream:!done});let n;
        while((n=pending.indexOf("\n"))!==-1){
          if(final||n>32000)throw Error("Invalid sample stream.");
          const row=JSON.parse(pending.slice(0,n));pending=pending.slice(n+1);
          if(row.error)throw Error(row.error);
          if(typeof row.delta==="string"&&row.delta){
            text+=row.delta;if(text.length>12000)throw Error("Sample exceeded its limit.");
            area.textContent=text;
          } else if(row.done?.model==="qwen/qwen3.8-27b"&&row.done.reply===text.trim()&&text.trim()){
            final=true;area.textContent=row.done.reply;
          } else throw Error("Invalid or incomplete sample.");
        }
        if(done)break;
      }
      if(!final||pending)throw Error("No completed sample.");
      state.textContent=isTyped?"Test message complete.":"Public chat sample complete.";
    }catch(e){
      if(active===turn){area.textContent="";state.textContent=e.name==="AbortError"?"The fixed sample timed out.":(e.message||"The fixed sample failed.");}
    }finally{
      clearTimeout(timeout);
      void reader?.cancel().catch(()=>{});
      if(active===turn){if(isTyped)allowTyped.checked=false;active=null;update();}
    }
  }
  $("test-speech").onclick=async()=>{
    if(!allow.checked||active||speaking||!samples?.speech.includes("public-ta-pesu-cc0"))return;
    speaking=true;update();$("speech-result").textContent="";state.textContent="Sending the fixed public clip…";
    const ctrl=new AbortController(), timeout=setTimeout(()=>ctrl.abort(),22000);
    try{
      const r=await send("public-speech",{sample:"public-ta-pesu-cc0"},ctrl.signal);
      const d=await r.json();
      if(!r.ok||d.model!=="whisper-large-v3"||typeof d.text!=="string")throw Error(d.error || "Public clip test failed.");
      $("speech-result").textContent=d.text;state.textContent="Public clip final transcript received.";
    }catch(e){state.textContent=e.name==="AbortError"?"The public clip timed out.":(e.message||"Public clip test failed.");}
    finally{clearTimeout(timeout);speaking=false;update();}
  };
  select.onchange=()=>{$("prompt-sample").textContent=samples?.chat[select.value]||"";};
  if(location.protocol!=="https:"||!window.isSecureContext||!crypto.randomUUID){state.textContent="Use the approved private HTTPS pilot link.";return;}
  fetch(path+"catalog",{cache:"no-store",mode:"same-origin",credentials:"same-origin",redirect:"error"})
    .then(async r=>{if(!r.ok)throw Error();samples=await r.json();$("typed-section").hidden=!samples.typedChat;for(const name of Object.keys(samples.chat)){
      const option=document.createElement("option");option.value=name;option.textContent=name;select.append(option);}
      select.onchange();update();
      if (Array.isArray(samples.liveMic)) document.dispatchEvent(new CustomEvent("oxygen-mic-ready", {detail:{languages:samples.liveMic,csrf:samples.csrf}}));
    }).catch(()=>{state.textContent="Private sample catalog is unavailable.";});
})();
