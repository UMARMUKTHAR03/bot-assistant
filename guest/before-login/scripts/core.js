"use strict";
const $ = (id) => document.getElementById(id);
const icons = {
  'catalog-search':'<circle cx="10.5" cy="10.5" r="5.5"/><path d="m15 15 4.5 4.5"/>',
  'sidebar-edit':'<path d="M11 5H6.1A2.1 2.1 0 0 0 4 7.1V18a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-5"/><path d="m9.1 15.7.8-3.3 7.9-7.9a1.8 1.8 0 0 1 2.5 2.5l-7.9 7.9-3.3.8zm7.4-10 2.5 2.5"/>',
  'sidebar-image':'<rect x="3.1" y="10.1" width="13.3" height="10.5" rx="2.7" transform="rotate(-17 9.75 15.35)"/><path d="M10 7.6l1.2-4.1a2.2 2.2 0 0 1 2.6-1.4l5.6 1.5A2.6 2.6 0 0 1 21 6.8l-2 7.6M4.4 18.1l2.9-4.4 3.3 1.8 2.6-2.3 2.5 1.6"/><circle cx="7.2" cy="11.6" r=".65" fill="currentColor" stroke="none"/>',
  'sidebar-plugin':'<circle cx="12" cy="12" r="9.1"/><path d="M10 7.1v3.2m4-3.2v3.2m-5.7 0h7.4v1.9a3.7 3.7 0 0 1-7.4 0v-1.9zm3.7 5.6v1.6"/>',
  'sidebar-card':'<path d="M11 3.2a2.2 2.2 0 0 1 2 0l6.6 3.4a2.1 2.1 0 0 1 1.2 1.9v6.9a2.1 2.1 0 0 1-1.2 1.9L13 20.8a2.2 2.2 0 0 1-2 0l-6.6-3.5a2.1 2.1 0 0 1-1.2-1.9V8.5a2.1 2.1 0 0 1 1.2-1.9Z"/><path d="m12 8.1 1.2 2.7 2.7 1.2-2.7 1.2-1.2 2.7-1.2-2.7L8 12l2.8-1.2z" fill="currentColor" stroke="none"/>',
  'sidebar-help':'<circle cx="12" cy="12" r="9.2"/><circle cx="12" cy="12" r="4.8"/><path d="m5.7 5.7 2.9 2.9m6.9 6.9 2.9 2.9m.1-12.7-2.9 2.9m-6.9 6.9-2.9 2.9"/>',
  'sidebar-research':'<path d="m3.2 9.9 13.3-6.3 2 4.4-13.3 6.3zm13.3-6.3 2.8-1.3 2.6 5.7-2.8 1.3m-14 5.1-1.1 2.8 4.7-2.2m3.7-.3 4.3 6.4m-4.3-6.4-4.3 6.4m4.3-6.4v7.1"/><circle cx="12.4" cy="13.8" r="1.3"/>',
  'sidebar-settings':'<path d="m10 2.8-.7 2.6-2 .9-2.4-.7-2 3.4 1.8 2v2l-1.8 2 2 3.4 2.4-.7 2 .9.7 2.6h4l.7-2.6 2-.9 2.4.7 2-3.4-1.8-2v-2l1.8-2-2-3.4-2.4.7-2-.9-.7-2.6z"/><circle cx="12" cy="12" r="3.15"/>',

  phone:'<rect x="7" y="2.5" width="10" height="19" rx="2"/><path d="M10.5 18h3"/>',
  device:'<rect x="4" y="3" width="16" height="12" rx="2"/><path d="M9 21h6m-3-6v6"/>',
  qr:'<rect x="3" y="3" width="6" height="6" rx="1"/><rect x="15" y="3" width="6" height="6" rx="1"/><rect x="3" y="15" width="6" height="6" rx="1"/><path d="M15 15h3v3h3v3m-6 0v-3m6-3h.01"/>',
  panel:'<rect x="3" y="4.5" width="18" height="15" rx="2"/><path d="M9 5v14"/>',
  edit:'<path d="M12 5H6a2 2 0 0 0-2 2v11a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2v-6"/><path d="m16 4 4 4M9 15l1-4 7-7a2.1 2.1 0 0 1 3 3l-7 7-4 1Z"/>',
  image:'<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="8" cy="9" r="1.5"/><path d="m4 17 4-4 3 3 4-5 5 5"/>',
  photo:'<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="8" cy="9" r="1.5"/><path d="m4 18 5-5 4 4m3-5v6m-3-3h6"/>',
  create:'<path d="M12 4H6a3 3 0 0 0-3 3v11a2 2 0 0 0 2 2h13a2 2 0 0 0 2-2v-6M4 17l4-4 3 3 3-3 5 4M18 2l1 3 3 1-3 1-1 3-1-3-3-1 3-1 1-3Z"/><circle cx="8" cy="9" r="1"/>',
  plugin:'<path d="M8 8V4m8 4V4M5 8h14m-1 0v3a6 6 0 0 1-12 0V8m6 9v4"/>',
  card:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 10h18M7 15h3"/>',
  help:'<circle cx="12" cy="12" r="9"/><path d="M9 9a3 3 0 1 1 4 2.8c-1 .4-1 1.2-1 2m0 3h.01"/>',
  research:'<circle cx="10.5" cy="10.5" r="6"/><path d="m15 15 5 5M8 10.5h5m-2.5-2.5v5"/>',
  settings:'<path d="M10 3h4l.6 2.4 2.1 1.2 2.4-.7 2 3.5-1.7 1.7v2.4l1.7 1.7-2 3.5-2.4-.7-2.1 1.2L14 21h-4l-.6-2.4-2.1-1.2-2.4.7-2-3.5 1.7-1.7v-2.4L2.9 8.8l2-3.5 2.4.7 2.1-1.2z"/><circle cx="12" cy="12" r="3"/>',
  add:'<path d="M12 5v14M5 12h14"/>',
  close:'<path d="m6 6 12 12M18 6 6 18"/>',
  clip:'<path d="m19 10-8 8a4 4 0 0 1-6-6l9-9a3 3 0 0 1 4 4l-9 9a1.5 1.5 0 0 1-2-2l8-8"/>',
  shield:'<path d="M12 3 4.5 6.2v5.1c0 4.8 3.2 8.7 7.5 9.9 4.3-1.2 7.5-5.1 7.5-9.9V6.2L12 3Z"/><path d="m9 12 2 2 4-4"/>',
  sparkle:'<path d="M12 2.5c.9 5.6 3.1 7.8 8.5 9.5-5.4 1.7-7.6 3.9-8.5 9.5-.9-5.6-3.1-7.8-8.5-9.5 5.4-1.7 7.6-3.9 8.5-9.5Z"/>',
  globe:'<circle cx="12" cy="12" r="9"/><ellipse cx="12" cy="12" rx="4" ry="9"/><path d="M3 12h18"/>',
  mic:'<rect x="9" y="3" width="6" height="12" rx="3"/><path d="M5 11a7 7 0 0 0 14 0m-7 7v3m-3 0h6"/>',
  voice:'<path d="M4 10v4m4-8v12m4-15v18m4-15v12m4-8v4"/>',
  arrow:'<path d="M12 20V4m-6 6 6-6 6 6"/>',
  stop:'<rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor"/>',
  back:'<path d="M20 12H4m6-6-6 6 6 6"/>',
  forward:'<path d="m9 5 7 7-7 7"/>'
};
const icon = (name) => `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name] || ""}</svg>`;
document.querySelectorAll("[data-icon]").forEach(node => node.innerHTML = icon(node.dataset.icon));
const prompt = $("prompt"), modal = $("info"), mobile = matchMedia("(max-width:767px)");
const messages = $("messages"), chat = $("chat");
let desktopOpen = true, search = false, photo = null, request = null, recognition = null, historyTurns = [];
let imageDraft = "", imagePhoto = null;
const pluginQueries = new Map();
const pluginCategories = Object.freeze({
  all:{title:"All ChatTPG tools",intro:"Browse every supported connector and workspace tool."},
  connectors:{title:"Connectors",intro:"Browse supported read-only third-party connections.",group:"Connectors"},
  workspace:{title:"Workspace tools",intro:"Browse built-in and host-configured ChatTPG tools.",group:"Workspace tools"},
});
const PLUGIN_PREVIEW_COUNT = 6;
