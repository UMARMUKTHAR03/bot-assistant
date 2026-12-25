"use strict";
// Appearance is a same-browser choice, not a credential or account record.
// This deliberately small first-party script runs before app styles/scripts.
(()=>{
  const key="oxygen-preview-theme";
  const valid=value=>["system","light","dark","black"].includes(value);
  const read=()=>{
    try{const value=localStorage.getItem(key);return valid(value)?value:null;}
    catch{return null;}
  };
  let choice=read();
  const paint=value=>{
    const theme=valid(value)?value:"light",root=document.documentElement;
    root.dataset.theme=theme;
    root.dataset.authTheme=theme;
    const scheme=document.querySelector('meta[name="color-scheme"]');
    if(scheme)scheme.content=theme==="dark"||theme==="black"?"dark":"light";
    const color=document.querySelector('meta[name="theme-color"]');
    if(color)color.content=theme==="black"?"#000000":theme==="dark"?"#12151a":"#ffffff";
  };
  const choose=value=>{
    if(!valid(value))return false;
    choice=value;paint(value);
    try{localStorage.setItem(key,value);return true;}catch{return false;}
  };
  const sync=()=>{
    choice=read();paint(choice||"light");
    window.dispatchEvent(new CustomEvent("chattpg:appearancechange",{detail:{theme:choice||"light",explicit:choice!==null}}));
  };
  window.chatTPGAppearance=Object.freeze({get:()=>choice,paint,choose});
  paint(choice||"light");
  window.addEventListener("storage",event=>{if(event.key===key||event.key===null)sync();});
  window.addEventListener("pageshow",event=>{if(event.persisted)sync();});
})();
