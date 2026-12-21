"use strict";
// Microsoft is a signup-only placeholder, not an identity-provider action.
(() => {
  const dialog = document.querySelector("#demo-auth.demo-auth--pilot");
  const microsoft = document.getElementById("demo-microsoft-signup");
  if (!dialog || !microsoft) return;
  const update = () => { microsoft.hidden = !dialog.open || !/^#signup(?:\?|$)/.test(location.hash); };
  new MutationObserver(update).observe(dialog, {attributes:true, attributeFilter:["open"], childList:true, subtree:true});
  window.addEventListener("hashchange", update);
  update();
})();
