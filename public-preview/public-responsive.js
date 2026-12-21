"use strict";
(() => {
  const disclosure=document.getElementById("public-text-disclosure");
  if (disclosure) {
    panels["data-use"].cards.push(["Before sending", disclosure.textContent]);
    document.getElementById("public-data-use")?.addEventListener("click",()=>setMenu(false));
    // Pending, rejected and stopped turns must not hide the initial disclosure.
    document.addEventListener("oxygen:guest-reply-ready",()=>{
      disclosure.hidden=true;
      document.getElementById("composer")?.removeAttribute("aria-describedby");
    },{once:true});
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
    // Preserve a pre-focus baseline for browsers that resize their layout along
    // with the visual viewport (e.g. interactive-widget=resizes-content).
    // Do not compare portrait height with landscape or count pinch zoom.
    if (width!==restingWidth) { restingWidth=width; restingHeight=0; }
    if ((!editing || !restingHeight) && atNormalScale) restingHeight=window.innerHeight;
    const keyboard=touch.matches && editing && atNormalScale && Number.isFinite(height) &&
      height>=100 && Math.max(window.innerHeight,restingHeight)-height>80;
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
