"use strict";
(() => {
  const mic=document.getElementById("dictate"), dlg=document.getElementById("pilot-mic-dialog");
  const close=document.getElementById("mic-close"), discard=document.getElementById("mic-discard");
  let available=false;
  document.addEventListener("oxygen-mic-ready",()=>{available=true;},{once:true});
  mic.addEventListener("click",event=>{
    event.preventDefault();event.stopImmediatePropagation();
    if(!available || !dlg.show){say("Private microphone test is not connected.");return;}
    if(!dlg.open){dlg.show();mic.setAttribute("aria-pressed","true");}
  },true);
  function done(){if(!discard.disabled)discard.click();if(dlg.open)dlg.close();}
  const clearNativeDictation=cancelDictation;
  cancelDictation=function(notice){if(dlg.open)done();return clearNativeDictation(notice);};
  close.onclick=done;
  dlg.addEventListener("cancel",event=>{event.preventDefault();done();});
  dlg.addEventListener("close",()=>{mic.setAttribute("aria-pressed","false");if(document.activeElement!==document.getElementById("prompt"))mic.focus();});
  document.addEventListener("oxygen-mic-draft-added",()=>{if(dlg.open)dlg.close();document.getElementById("prompt").focus();});
})();
