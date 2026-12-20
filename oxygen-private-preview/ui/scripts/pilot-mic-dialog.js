"use strict";
(() => {
  const byId=id=>document.getElementById(id);
  const mic=byId("dictate"), inline=byId("mic-inline"), notice=byId("mic-consent"), status=byId("mic-status");
  const start=byId("mic-start"), cancel=byId("mic-discard"), accept=byId("mic-accept");
  let available=false, optedIn=false;
  function sync(phase, message) {
    const busy=["starting","recording","stopping","transcribing"].includes(phase);
    const asking=phase==="consent";
    inline.dataset.busy=String(busy || asking);
    byId("composer").classList.toggle("dictation-active",busy || asking);
    inline.dataset.phase=phase;
    inline.hidden=!(busy||asking||message);
    notice.hidden=!asking;
    byId("mic-controls").hidden=!busy;
    status.hidden=!message;
    mic.setAttribute("aria-pressed",String(busy));
  }
  function begin() {
    if(!available){say("Microphone is unavailable.");return;}
    if(!optedIn) {
      status.textContent="";
      sync("consent","");
      accept.focus();
    } else start.click();
  }
  mic.addEventListener("click",event=>{
    event.preventDefault();event.stopImmediatePropagation();
    if(inline.dataset.busy!=="true")begin();
  },true);
  accept.onclick=()=>{optedIn=true;notice.hidden=true;start.click();};
  byId("mic-decline").onclick=()=>{sync("idle","");mic.focus();};
  cancel.addEventListener("click",event=>{if(event.isTrusted)mic.focus({preventScroll:true});});
  document.addEventListener("oxygen-mic-ready",()=>{available=true;},{once:true});
  document.addEventListener("oxygen-mic-state",e=>sync(e.detail.phase,e.detail.message));
  const clearNativeDictation=cancelDictation;
  cancelDictation=function(noticeText){
    if(inline.dataset.phase==="consent") sync("idle","");
    else if(inline.dataset.busy==="true")cancel.click();
    status.textContent="";sync("idle","");
    return clearNativeDictation(noticeText);
  };
  inline.addEventListener("keydown",event=>{
    if(event.key!=="Escape")return;
    event.preventDefault();
    if(!notice.hidden)byId("mic-decline").click();
    else if(!cancel.disabled)cancel.click();
  });
  document.addEventListener("oxygen-mic-draft-added",()=>byId("prompt").focus({preventScroll:true}));
})();
