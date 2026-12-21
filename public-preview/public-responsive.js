"use strict";
(() => {
  const viewport=window.visualViewport, root=document.documentElement;
  const field=document.getElementById("prompt");
  if (!viewport || !field) return;
  const touch=window.matchMedia("(pointer: coarse)");
  let frame=0;
  const sync=()=>{
    frame=0;
    // Chromium can resize its layout for the keyboard; Safari can shrink just the
    // visual viewport. React only to the latter, and never to user pinch-zoom.
    const height=Math.floor(viewport.height);
    const shrunk=touch.matches && document.activeElement===field && viewport.scale===1
      && Number.isFinite(height) && height>=100 && window.innerHeight-height>80;
    root.classList.toggle("oxygen-soft-keyboard",shrunk);
    if(shrunk)root.style.setProperty("--oxygen-visible-height",height+"px");
    else root.style.removeProperty("--oxygen-visible-height");
  };
  const change=()=>{if(!frame)frame=requestAnimationFrame(sync);};
  viewport.addEventListener("resize",change,{passive:true});
  window.addEventListener("resize",change,{passive:true});
  field.addEventListener("focus",change);
  field.addEventListener("blur",change);
})();
