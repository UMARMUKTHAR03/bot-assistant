"use strict";
(() => {
  document.getElementById("public-data-use")?.addEventListener("click",()=>setMenu(false));
  const voice=document.getElementById("voice"), composer=document.getElementById("composer");
  if(voice?.disabled && composer){
    // Voice is a separate feature from dictation. For the unified guest entry
    // offer an explanation/real workspace sign-in, never initiate a call or
    // microphone permission. A standalone demo remains visibly disabled.
    const infoOnly=!!document.body.dataset.guestAuth;
    if(infoOnly){
      voice.disabled=false;
      voice.dataset.voiceInfo="true";
      voice.dataset.oxygenAria=voice.dataset.oxygenTitle="About Oxygen Voice";
      voice.setAttribute("aria-label",uiText("About Oxygen Voice"));
      voice.title=uiText("About Oxygen Voice");
      voice.setAttribute("aria-haspopup","dialog");
      voice.onclick=()=>presentDialog({
        glyph:"voice",
        title:"Voice in Oxygen",
        text:"Voice calls are not available to guests. Dictation converts speech to editable text; it is not a conversation. Sign in to open your workspace and check available voice options. This screen does not access your microphone."
      });
    }
    const note=document.createElement("p"); note.id="guest-voice-note";
    const refresh=()=>{
      note.dataset.oxygenText=infoOnly ? "Voice calls are not available to guests. Learn about Voice." : document.getElementById("dictate")?.disabled ? "Voice calls are unavailable here. Type a message instead." : "Voice calls are unavailable here. Dictation converts speech to editable text.";
      note.textContent=uiText(note.dataset.oxygenText);
      note.hidden=voice.hidden;
    };
    voice.setAttribute("aria-describedby",note.id); composer.after(note); refresh();
    new MutationObserver(refresh).observe(voice,{attributes:true,attributeFilter:["hidden","disabled"]});
  }
  if(document.body.dataset.guestAuth){
    const search=document.querySelector("#search-mode"), label=search?.querySelector("span[data-oxygen-text]");
    if(label && document.body.dataset.guestSearch!=="tavily-basic"){
      label.dataset.oxygenText="Search preview (not connected)"; label.textContent=uiText("Search preview (not connected)");
    }
  }
  const viewport=window.visualViewport, root=document.documentElement;
  const field=document.getElementById("prompt");
  const layout=document.querySelector(".layout");
  if (!viewport || !field || !layout) return;
  const touch=window.matchMedia("(pointer: coarse)");
  let frame=0, restingHeight=0, restingWidth=0, lastTouch=null;
  const sync=()=>{
    frame=0;
    const height=Math.floor(viewport.height), width=Math.floor(window.innerWidth);
    const atNormalScale=Math.abs(viewport.scale-1)<.01;
    const editing=document.activeElement===field;
    const researchEditing=document.activeElement?.id==="guest-brief-query";
    // Preserve a pre-focus baseline for browsers that resize their layout along
    // with the visual viewport (e.g. interactive-widget=resizes-content).
    // Do not compare portrait height with landscape or count pinch zoom.
    if (width!==restingWidth) { restingWidth=width; restingHeight=0; }
    if (((!editing && !researchEditing) || !restingHeight) && atNormalScale) restingHeight=window.innerHeight;
    const keyboard=touch.matches && editing && atNormalScale && Number.isFinite(height) &&
      height>=100 && Math.max(window.innerHeight,restingHeight)-height>80;
    const researchKeyboard=touch.matches && researchEditing && atNormalScale && Number.isFinite(height) && height>=100 && Math.max(window.innerHeight,restingHeight)-height>80;
    root.classList.toggle("oxygen-research-keyboard",researchKeyboard);
    if(researchKeyboard){root.style.setProperty("--oxygen-research-visible-height",height+"px");root.style.setProperty("--oxygen-research-visible-top",(Number.isFinite(viewport.offsetTop)?Math.max(0,Math.round(viewport.offsetTop)):0)+"px");}
    else{root.style.removeProperty("--oxygen-research-visible-height");root.style.removeProperty("--oxygen-research-visible-top");}
    root.classList.toggle("oxygen-soft-keyboard",keyboard);
    root.classList.toggle("oxygen-short-keyboard",keyboard && height<265);
    if(keyboard) {
      root.style.setProperty("--oxygen-visible-height",height+"px");
      // Safari can pan as well as resize its visible area when focusing an input.
      const offset=Number.isFinite(viewport.offsetTop) ? Math.max(0,Math.round(viewport.offsetTop)) : 0;
      root.style.setProperty("--oxygen-visible-top",offset+"px");
    } else {
      root.style.removeProperty("--oxygen-visible-height");
      root.style.removeProperty("--oxygen-visible-top");
    }
  };
  const change=()=>{if(!frame)frame=requestAnimationFrame(sync);};
  viewport.addEventListener("resize",change,{passive:true});
  viewport.addEventListener("scroll",change,{passive:true});
  window.addEventListener("resize",change,{passive:true});
  field.addEventListener("focus",change);
  field.addEventListener("blur",change);
  document.addEventListener("focusin",event=>{if(event.target.id==="guest-brief-query")change();});
  document.addEventListener("focusout",event=>{if(event.target.id==="guest-brief-query")change();});
  sync();

  // Some Safari versions expose a blank strip on vertical edge drags with
  // the keyboard open even when root overflow is contained. Preserve scroll
  // within the message log, textarea, and other inner scroll containers.
  document.addEventListener("touchstart",event=>{
    lastTouch=event.touches.length===1 ? event.touches[0] : null;
  },{passive:true});
  document.addEventListener("touchmove",event=>{
    if (!lastTouch || event.touches.length!==1) { lastTouch=null; return; }
    const finger=event.touches[0];
    const dy=finger.clientY-lastTouch.clientY, dx=finger.clientX-lastTouch.clientX;
    lastTouch=finger;
    if (!root.classList.contains("oxygen-soft-keyboard") || Math.abs(dy)<=Math.abs(dx) ||
        Math.abs(viewport.scale-1)>=.01 || !event.cancelable ||
        !(event.target instanceof Element) || !layout.contains(event.target)) return;
    for (let node=event.target;node && node!==layout;node=node.parentElement) {
      const max=node.scrollHeight-node.clientHeight;
      const style=getComputedStyle(node);
      if(max<=1 || !/^(auto|scroll|overlay)$/.test(style.overflowY)) continue;
      if(dy>0 ? node.scrollTop>1 : node.scrollTop<max-1) return;
      // Honor an inner scroll area's boundary even if an outer panel can scroll.
      if(/^(contain|none)$/.test(style.overscrollBehaviorY)) break;
    }
    event.preventDefault();
  },{passive:false});
  for(const name of ["touchend","touchcancel"]) {
    document.addEventListener(name,()=>{lastTouch=null;},{passive:true});
  }
})();
