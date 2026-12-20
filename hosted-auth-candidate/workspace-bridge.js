// Staged workspace chrome only. No native APIs, localStorage, credentials, or session cookies in JS.
(() => {
  "use strict";
  addEventListener("pageshow",e=>{if(e.persisted) location.reload();});
  const row=document.querySelector(".sidebar-account-row");
  const name=row?.querySelector(".user-meta > strong")?.textContent?.trim();
  const monogram=row?.querySelector(".user-monogram");
  if (name && monogram) monogram.textContent=Array.from(name).slice(0,2).join("").toLocaleUpperCase();
  const workspace=document.querySelector(".app-shell");
  if (!workspace) return;
  // Intentional preview scope: don't let unchanged native controls appear connected.
  for (const control of workspace.querySelectorAll("input,textarea,select,button,form,a")) {
    if (control instanceof HTMLAnchorElement) { control.removeAttribute("href"); control.setAttribute("aria-disabled","true"); }
    else if (control instanceof HTMLFormElement) control.inert=true;
    else if ("disabled" in control) control.disabled=true;
  }
  const toggle=document.querySelector("#sidebar-toggle"),close=document.querySelector("#sidebar-close-btn");
  const backdrop=document.querySelector("#sidebar-backdrop");
  const mobile=matchMedia("(max-width: 42rem)");
  const setDrawer=open=>{
    if(mobile.matches) document.body.classList.toggle("mobile-sidebar-open",open);
    else document.body.classList.toggle("sidebar-collapsed",!open);
    if(backdrop) backdrop.hidden=!open||!mobile.matches;
    toggle?.setAttribute("aria-expanded",String(open));
  };
  if(toggle) {
    toggle.disabled=false;
    toggle.setAttribute("aria-controls","sidebar");
    toggle.setAttribute("aria-expanded",String(!mobile.matches));
    toggle.onclick=()=>setDrawer(mobile.matches?!document.body.classList.contains("mobile-sidebar-open"):
      document.body.classList.contains("sidebar-collapsed"));
  }
  if(close) {close.disabled=false;close.onclick=()=>setDrawer(false);}
  if(backdrop) backdrop.onclick=()=>setDrawer(false);
  addEventListener("keydown",e=>{if(e.key==="Escape"&&mobile.matches)setDrawer(false);});
  if(row) {
    const logout=document.createElement("a");
    logout.href="/oxygen-account/logout";logout.textContent="Log out";
    row.append(logout);
  }
})();
