"use strict";
(() => {
  document.getElementById("public-data-use")?.addEventListener("click",()=>setMenu(false));
  const voice=document.getElementById("voice"), composer=document.getElementById("composer");
  if(voice?.disabled && composer){
    // Voice is a separate feature from dictation. For the unified guest entry
    // offer an explanation, never initiate a call or
    // microphone permission. A standalone demo remains visibly disabled.
    const infoOnly=!!document.body.dataset.guestAuth;
    if(infoOnly){
      voice.disabled=false;
      voice.dataset.voiceInfo="true";
      voice.dataset.oxygenAria=voice.dataset.oxygenTitle="About ChatTPG Voice";
      voice.setAttribute("aria-label",uiText("About ChatTPG Voice"));
      voice.title=uiText("About ChatTPG Voice");
      voice.setAttribute("aria-haspopup","dialog");
      voice.onclick=()=>presentDialog({
        glyph:"voice",
        title:"Voice in ChatTPG",
        text:"Voice could not start in this browser. Check microphone availability, or type a message. No microphone is accessed from this screen."
      });
    }
    const note=document.createElement("p"); note.id="guest-voice-note";
    const refresh=()=>{
      note.dataset.oxygenText=infoOnly ? "Voice is unavailable in this browser." : document.getElementById("dictate")?.disabled ? "Voice calls are unavailable here. Type a message instead." : "Voice calls are unavailable here. Dictation converts speech to editable text.";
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
    // Use the existing genuine guest actions. Do not advertise signed-in
    // files, personal plugins, or a configured provider when unavailable.
    const menu=document.getElementById("tools-menu");
    const photo=document.getElementById("attach");
    const files=document.getElementById("guest-file-pick");
    const create=menu?.querySelector('[data-dialog="create"]');
    const research=menu?.querySelector('[data-dialog="research"]');
    const signInFiles=menu?.querySelector('[data-dialog="files"]');
    if (photo && files) photo.after(files);
    if (create && document.body.dataset.guestImages==="cloudflare-free" && search) search.before(create);
    const addDescription=(row,description)=>{
      if(!row)return;
      const title=row.querySelector("span[data-oxygen-text]");
      if(!title)return;
      // Keep the visible action as the accessible name and expose the
      // capability explanation independently, not duplicated in the name.
      title.id=title.id||"guest-tool-title-"+(row.id||row.dataset.dialog);
      const desc=document.createElement("span");
      desc.className="guest-tool-description";
      desc.id=title.id+"-description";
      desc.dataset.oxygenText=description;
      desc.textContent=uiText(description);
      row.setAttribute("aria-labelledby",title.id);
      row.setAttribute("aria-describedby",desc.id);
      title.after(desc);
    };
    addDescription(photo,"Choose an image on this device");
    addDescription(files,document.body.dataset.guestFiles==="bounded"?"Select a supported document":"Preview locally");
    addDescription(search,document.body.dataset.guestSearch==="tavily-basic"?"Search public web sources":"No live search in this build");
    addDescription(create,document.body.dataset.guestImages==="cloudflare-free"?"Generate from a description":"Sign in to create");
    const guestBrief=document.getElementById("guest-brief-open");
    if(research&&guestBrief&&document.body.dataset.guestResearch==="brief"){
      menu.querySelector(".guest-tools-label")?.before(research);
      research.onclick=()=>{setMenu(false,true);guestBrief.click();};
      research.setAttribute("aria-haspopup","dialog");
    }
    addDescription(research,guestBrief?"Open a guest research brief; no search until Run":"Sign in for workspace research");
    addDescription(signInFiles,"Sign in to use workspace files");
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
