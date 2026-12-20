"use strict";
(async function(){
  const family=/iPhone|iPad|iPod/.test(navigator.userAgent)?"IOS":/Android/.test(navigator.userAgent)?"AND":"OTHER";
  const width=Math.round(innerWidth),height=Math.round(innerHeight);
  const bits=[];
  const frame=document.createElement("iframe");
  frame.title="Oxygen guest UI under test";
  frame.src="./index.html";
  const by=(id)=>document.getElementById(id);
  const delay=(ms)=>new Promise(r=>setTimeout(r,ms));
  const loaded=new Promise(resolve=>frame.addEventListener("load",()=>resolve(true),{once:true}));
  const wait=async(pred)=>{
    const end=Date.now()+1900;
    do{if(pred())return true;await delay(45);}while(Date.now()<end);
    return false;
  };
  const log=async (label,fn)=>{
    try{bits.push([label,!!(await fn())]);}
    catch{bits.push([label,false]);}
  };
  let terminal="";
  try{
    if(family==="OTHER" || width>560 || height<width) throw new Error("PORTRAIT_MOBILE_ONLY");
    document.body.append(frame);
    if(!(await Promise.race([loaded,delay(8000).then(()=>false)]))) throw new Error("LOAD");
    const d=frame.contentDocument,w=frame.contentWindow;
    if(!d || !w)throw new Error("LOAD");
    const el=id=>d.getElementById(id);
    if(!(await wait(()=>!!el("composer") && !!el("demo-auth"))))throw new Error("NOT_OXYGEN");
    const visible=n=>n&&n.getClientRects().length>0&&w.getComputedStyle(n).visibility!=="hidden";
    const rect=id=>el(id).getBoundingClientRect();
    const auth=el("demo-auth");
    const login=d.querySelector('#demo-account-actions a[href="#login"]');
    const focus=is=>d.activeElement===is;
    await log("Home",()=>{
      const composer=rect("composer");
      return visible(el("home-hero")||el("composer"))&&d.body.scrollWidth<=w.innerWidth+1&&
        Math.abs(composer.width-(w.innerWidth-24))<=2&&composer.height>=46&&composer.height<=52&&
        ["more","dictate","voice"].every(id=>visible(el(id))&&rect(id).width>=43&&rect(id).height>=43);
    });
    await log("Login",async()=>{
      login.click();
      if(!(await wait(()=>auth.open)))return false;
      await delay(220);
      const r=rect("demo-auth");
      const providers=[...auth.querySelectorAll(".demo-method")].filter(visible).map(n=>n.getAttribute("data-demo-method").toLowerCase()).join(",");
      return Math.abs(r.width-w.innerWidth)<=2&&Math.abs(r.bottom-w.innerHeight)<=4&&
        providers==="google,apple,phone"&&el("demo-address").readOnly;
    });
    await log("Close",async()=>{
      if(!auth.open)return false;
      el("demo-auth-close").click();
      return await wait(()=>!auth.open&&focus(login));
    });
    await log("Sidebar Search",async()=>{
      if(auth.open)return false;
      el("open-sidebar").click();
      const search=el("iphone-sidebar-search");
      if(!(await wait(()=>visible(search)))) return false;
      search.click();
      if(!(await wait(()=>auth.open&&w.location.hash.includes("chat-search"))))return false;
      el("demo-auth-close").click();
      return await wait(()=>!auth.open&&focus(search));
    });
    await log("Settings and Back",async()=>{
      if(auth.open)return false;
      const settings=el("iphone-drawer-settings");
      if(!visible(settings))return false;
      settings.click();
      if(!(await wait(()=>w.location.hash.includes("panel=settings")&&!visible(el("sidebar"))))) return false;
      const back=d.querySelector("#panel .back-link");
      if(!back)return false;
      back.click();
      return await wait(()=>visible(el("composer"))&&!w.location.hash.includes("panel=settings"));
    });
  }catch(e){
    terminal=["PORTRAIT_MOBILE_ONLY","LOAD","NOT_OXYGEN"].includes(e?.message)?e.message:"TEST_UNAVAILABLE";
  }finally{
    frame.remove();
    const passed=bits.filter(entry=>entry[1]).length;
    const code="OXY1-"+family+"-"+width+"x"+height+"-"+(terminal||bits.map(entry=>entry[1]?"P":"F").join(""));
    by("code").textContent=code;
    by("summary").textContent=terminal==="PORTRAIT_MOBILE_ONLY"?"Open this page in your phone browser in portrait.":terminal?"The test could not run. Send the code below.":passed+"/"+bits.length+" passed: "+bits.map(([label,pass])=>label+" "+(pass?"✓":"✗")).join(" · ");
    by("waiting").hidden=true;by("report").hidden=false;
    by("copy").onclick=async()=>{
      try{await navigator.clipboard.writeText(code);by("copy-status").textContent="Copied. Paste it into your Dot chat.";}
      catch{by("copy-status").textContent="Touch and hold the code to copy it.";}
    };
  }
})();
