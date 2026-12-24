"use strict";
let imageAspectRatio = "auto";
let imageSelectionVersion = 0;
const referenceTypes = new Set(["image/png","image/jpeg","image/webp","image/gif","image/avif"]);
function iconButton(id, glyph, label) {
  const button = document.createElement("button");
  button.id = id; button.type = "button"; button.className = "icon-button";
  button.innerHTML = icon(glyph);
  button.setAttribute("aria-label",label); button.title = label;
  return button;
}
function imageComposer(panel) {
  const form = document.createElement("form");
  form.className = "composer image-composer"; form.setAttribute("aria-label","ChatTPG Images preview");
  const label = textNode("label","Image description"); label.htmlFor = "image-description"; label.className = "sr-only";
  const field = document.createElement("textarea");
  Object.assign(field,{id:"image-description",dir:"auto",rows:1,maxLength:1000,placeholder:"Describe an image",value:imageDraft});
  const status = document.createElement("p"); status.id = "image-status"; status.className = "status"; status.setAttribute("role","status"); status.hidden = true;
  const unified=!!document.body.dataset.guestAuth;
  const note = textNode("p",unified
    ? "Guest image generation is unavailable here. Your description and photo stay in this tab; signing in does not submit them."
    : "Preview only. Your description and reference photo stay in this tab. Image generation and editing are not connected. Continue to see the demo sign-in screen.");
  note.id = "image-help"; note.className = "panel-note";
  field.setAttribute("aria-describedby",note.id);
  form.setAttribute("aria-describedby",note.id);
  const ratioLabel = textNode("label","Aspect ratio (draft only)");
  ratioLabel.htmlFor = "image-aspect-ratio";
  const ratio = document.createElement("select"); ratio.id = ratioLabel.htmlFor;
  for (const [value, title] of [["auto","Auto"],["square","Square · 1:1"],["portrait","Portrait · 2:3"],["landscape","Landscape · 3:2"]]) {
    ratio.append(new Option(title,value));
  }
  ratio.value = imageAspectRatio;
  ratio.onchange = () => { imageAspectRatio = ratio.value; };
  const options = document.createElement("p"); options.className = "panel-note";
  options.append(ratioLabel, " ", ratio);
  options.hidden=unified;
  const actions = document.createElement("div"); actions.className = "composer-actions";
  const left = document.createElement("div"), right = document.createElement("div");
  left.className = right.className = "tools";
  const details = document.createElement("details"); details.id = "image-tools"; details.className = "tools-root";
  const plus = document.createElement("summary"); plus.id = "image-plus"; plus.className = "icon-button tool-button";
  plus.innerHTML = icon("add"); plus.setAttribute("aria-label","Image tools"); plus.title = "Image tools";
  const menu = document.createElement("div"); menu.className = "tools-menu";
  const attach = textNode("button","Add reference photo"); attach.type = "button"; attach.className = "nav-item";
  const glyph = document.createElement("i"); glyph.innerHTML = icon("photo"); attach.prepend(glyph);
  const file = document.createElement("input"); file.type = "file"; file.id = "image-reference-input";
  file.accept = Array.from(referenceTypes).join(","); file.hidden = true;
  attach.onclick = () => { details.open = false; plus.focus(); file.click(); };
  menu.append(attach); details.append(plus,menu); left.append(details,file);
  const microphone = iconButton("image-dictate","mic","Dictate image description");
  microphone.disabled = true;
  microphone.hidden = unified;
  microphone.setAttribute("aria-label","Image dictation unavailable in this preview");
  microphone.title = "Image dictation unavailable in this preview";
  const send = iconButton("image-send","arrow",unified?"Continue to sign in":"Continue to demo sign-in"); send.classList.add("round","primary"); send.type = "submit";
  right.append(microphone,send); actions.append(left,right);
  const attachment = document.createElement("div"); attachment.className = "attachment";
  const thumb = document.createElement("img"); thumb.width = 38; thumb.height = 38; thumb.alt = "";
  const inspect = textNode("button",""); inspect.type = "button"; inspect.className = "photo-button"; inspect.setAttribute("aria-label","View reference photo");
  inspect.append(thumb);
  const name = document.createElement("span"); name.className = "photo-filename";
  const remove = iconButton("image-remove-photo","close","Remove reference photo");
  attachment.append(inspect,name,remove);
  function announce(text) { status.hidden = !text; status.textContent = text; }
  function update() {
    imageDraft = field.value;
    send.disabled = !field.value.trim();
    field.style.height = "auto";
    field.style.height = Math.min(148,field.scrollHeight) + "px";
  }
  function refreshPhoto() {
    attachment.hidden = !imagePhoto;
    if (imagePhoto) { thumb.src = imagePhoto.url; name.textContent = imagePhoto.name; }
    else { thumb.removeAttribute("src"); name.textContent = ""; }
  }
  function clearReference() {
    imageSelectionVersion++;
    if (imagePhoto) URL.revokeObjectURL(imagePhoto.url);
    imagePhoto = null; file.value = ""; refreshPhoto();
  }
  async function chooseReference(files) {
    const version = ++imageSelectionVersion;
    const chosen = files.length === 1 ? files[0] : null;
    if (!chosen || !referenceTypes.has(chosen.type) || !chosen.size || chosen.size > 8 * 1024 * 1024) {
      announce("Choose one PNG, JPEG, WebP, GIF or AVIF image up to 8 MB. Any existing reference was kept.");
      return;
    }
    const url = URL.createObjectURL(chosen);
    try {
      const testImage = new Image(); testImage.src = url;
      await testImage.decode();
    } catch {
      URL.revokeObjectURL(url);
      if (version === imageSelectionVersion) announce("This image could not be opened. Any existing reference was kept.");
      return;
    }
    if (version !== imageSelectionVersion) { URL.revokeObjectURL(url); return; }
    if (imagePhoto) URL.revokeObjectURL(imagePhoto.url);
    imagePhoto = {url,name:chosen.name};
    // A panel may be re-rendered while a file is decoding (e.g. Back from the demo gate).
    if (form.isConnected) refreshPhoto();
    else if ($("image-reference-input")) $("image-reference-input").dispatchEvent(new Event("oxygen-reference-changed"));
    announce("The reference photo stays in this tab. It has not been uploaded or analyzed.");
  }
  file.addEventListener("oxygen-reference-changed",refreshPhoto);
  file.onchange = () => {
    const files = Array.from(file.files || []);
    file.value = "";
    if (files.length) void chooseReference(files);
  };
  form.addEventListener("dragover", event => {
    if (Array.from(event.dataTransfer?.types || []).includes("Files")) {
      event.preventDefault(); event.dataTransfer.dropEffect = "copy";
    }
  });
  form.addEventListener("drop", event => {
    if (!event.dataTransfer?.files.length) return;
    event.preventDefault();
    void chooseReference(Array.from(event.dataTransfer.files));
  });
  field.addEventListener("paste", event => {
    const files = Array.from(event.clipboardData?.files || []);
    if (!files.length) return;
    event.preventDefault();
    void chooseReference(files);
  });
  remove.onclick = () => { clearReference(); announce(""); field.focus(); };
  inspect.onclick = () => {
    if (imagePhoto) openDialog("preview",{
      photoUrl:imagePhoto.url,photoLabel:imagePhoto.name,requiresAccount:false,
      text:"This photo is only in this tab. It has not been uploaded or analyzed."
    });
  };
  field.oninput = update;
  field.onkeydown = event => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
      event.preventDefault();
      if (!send.disabled) form.requestSubmit();
    }
  };
  form.onsubmit = event => {
    event.preventDefault();
    if (!field.value.trim()) return;
    // Keep this image-only draft out of the unrelated public text Chat.
    return openGuestAuth("#login?view=images",field);
  };
  const examples = document.createElement("section");
  examples.className = "image-examples";
  examples.setAttribute("aria-label", uiText("Example prompts"));
  const exHead = textNode("h2", uiText("Example prompts"));
  exHead.className = "image-examples-heading";
  const exNote = textNode("p", uiText("Select an example to fill the box. Nothing is generated automatically."));
  exNote.className = "image-examples-note";
  const grid = document.createElement("div");
  grid.className = "image-examples-grid";
  const undo = textNode("button", "Restore previous draft");
  undo.type = "button"; undo.className = "image-example-undo pill"; undo.hidden = true;
  let previousDraft = null;
  function forgetPrevious() { previousDraft = null; undo.hidden = true; }
  field.addEventListener("input", forgetPrevious);
  undo.onclick = () => {
    if (previousDraft === null) return;
    field.value = previousDraft; forgetPrevious(); update();
    announce("Previous draft restored. Nothing was sent."); field.focus();
  };
  const samples = [
    {
      title: "Mountain sunrise",
      prompt: "Minimalist misty mountain peaks at sunrise, soft pastel sky, editorial poster style",
      art: '<svg viewBox="0 0 160 120" aria-hidden="true"><defs><linearGradient id="ox-img-1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#f7c8a2"/><stop offset=".55" stop-color="#e8d6f0"/><stop offset="1" stop-color="#a8c9ea"/></linearGradient></defs><rect width="160" height="120" fill="url(#ox-img-1)"/><circle cx="106" cy="40" r="15" fill="#fff5d6"/><path d="M0 92 42 46l30 34 26-26 32 30 30-20v56H0z" fill="#637ba8"/><path d="M0 100l54-36 38 30 34-22 34 24v24H0z" fill="#3b4d71" opacity=".9"/></svg>'
    },
    {
      title: "Botanical study",
      prompt: "Botanical watercolor illustration of eucalyptus leaves on warm textured paper, clean daylight",
      art: '<svg viewBox="0 0 160 120" aria-hidden="true"><rect width="160" height="120" fill="#f2efe7"/><path d="M36 106C54 78 86 48 122 18" stroke="#53745b" stroke-width="2.5" fill="none" stroke-linecap="round"/><ellipse cx="64" cy="70" rx="18" ry="9" transform="rotate(-32 64 70)" fill="#7ea383"/><ellipse cx="88" cy="50" rx="16" ry="8" transform="rotate(-28 88 50)" fill="#62896a"/><ellipse cx="52" cy="48" rx="14" ry="8" transform="rotate(24 52 48)" fill="#96b698"/><ellipse cx="104" cy="64" rx="15" ry="7.5" transform="rotate(28 104 64)" fill="#89aa8a"/><ellipse cx="78" cy="84" rx="14" ry="7" transform="rotate(22 78 84)" fill="#6e9374"/></svg>'
    },
    {
      title: "Warm desk lamp",
      prompt: "Cozy minimalist study desk with a ceramic lamp casting warm dusk light, architectural illustration",
      art: '<svg viewBox="0 0 160 120" aria-hidden="true"><rect width="160" height="120" fill="#1e2438"/><polygon points="78,42 128,96 34,96" fill="#ffdfa0" opacity=".24"/><rect x="0" y="96" width="160" height="24" fill="#3a3340"/><rect x="69" y="88" width="22" height="8" rx="2" fill="#d9cbb8"/><rect x="78" y="54" width="4" height="34" fill="#c7b8a3"/><path d="M58 56h44l-9-22H67z" fill="#e6a95e"/><ellipse cx="80" cy="56" rx="22" ry="4" fill="#fff0c4"/></svg>'
    },
    {
      title: "Ocean glass waves",
      prompt: "Abstract translucent blue-green ocean waves sculpted from layered frosted glass, studio lighting",
      art: '<svg viewBox="0 0 160 120" aria-hidden="true"><defs><linearGradient id="ox-img-4" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#0f2942"/><stop offset="1" stop-color="#19647e"/></linearGradient></defs><rect width="160" height="120" fill="url(#ox-img-4)"/><path d="M0 58q40-26 80 0t80 0v62H0z" fill="#3fa7d6" opacity=".45"/><path d="M0 72q40-22 80 0t80 0v48H0z" fill="#59cdbe" opacity=".55"/><path d="M0 88q40-18 80 0t80 0v32H0z" fill="#b4f0e8" opacity=".68"/></svg>'
    },
    {title:"Rainy window", prompt:"Rain on a blue evening window, soft amber light behind the glass, quiet geometric illustration", art:'<svg viewBox="0 0 160 120" aria-hidden="true"><rect width="160" height="120" fill="#24364b"/><path fill="#f1c17d" d="M52 28h56v72H52z"/><path stroke="#3d536e" stroke-width="5" d="M80 28v72M52 65h56"/><path stroke="#99cad8" stroke-linecap="round" stroke-width="3" d="m24 24-5 8m13 25-8 13m107-40-6 11m6 31-5 9m-78 20-4 6"/></svg>'},
    {title:"Coffee still life", prompt:"An overhead study of a blue coffee cup on a terracotta table, bold flat colors and soft afternoon light", art:'<svg viewBox="0 0 160 120" aria-hidden="true"><rect width="160" height="120" fill="#c57e68"/><path d="M0 103 112 0H60L0 54z" fill="#e4a98c"/><ellipse cx="78" cy="67" rx="39" ry="29" fill="#885749"/><circle cx="75" cy="59" r="30" fill="#c2d7db"/><path d="M96 51q22-6 17 9-2 7-15 5" fill="none" stroke="#558093" stroke-width="6"/><circle cx="75" cy="57" r="23" fill="#558093"/><circle cx="75" cy="57" r="18" fill="#56382d"/></svg>'},
    {title:"Night railway", prompt:"A quiet railway platform under a starry blue sky, subtle symmetrical perspective, warm pools of light", art:'<svg viewBox="0 0 160 120" aria-hidden="true"><rect width="160" height="120" fill="#18283f"/><circle cx="124" cy="25" r="10" fill="#d5e4ff"/><path d="M80 62 15 120H145z" fill="#465c70"/><path d="M77 63 49 120M83 63l28 57" fill="none" stroke="#9cb1be" stroke-width="3"/><path d="M0 73h50V57H0zM110 58h50v16h-50z" fill="#263951"/><path d="M24 82V32h24M136 82V32h-24" stroke="#637c96" stroke-width="3" fill="none"/><circle cx="48" cy="32" r="5" fill="#f8cf86"/><circle cx="112" cy="32" r="5" fill="#f8cf86"/></svg>'},
    {title:"Geometric garden", prompt:"A colorful geometric garden with sculpted shrubs and a small fountain, playful vector illustration", art:'<svg viewBox="0 0 160 120" aria-hidden="true"><rect width="160" height="120" fill="#f3e7ce"/><path d="M16 92h128v28H16z" fill="#9bb39a"/><circle cx="36" cy="67" r="25" fill="#76957b"/><circle cx="124" cy="67" r="25" fill="#547b67"/><path d="M80 39v26" stroke="#496f81" stroke-width="4"/><path d="M80 41Q63 21 57 53M80 41q17-20 23 12" stroke="#74b5c4" stroke-width="3" fill="none"/><ellipse cx="80" cy="84" rx="29" ry="12" fill="#527e8a"/><ellipse cx="80" cy="79" rx="27" ry="8" fill="#a4d4d0"/><circle cx="22" cy="21" r="9" fill="#efbe75"/></svg>'}
  ];
  for (const item of samples) {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "image-example-card";
    card.setAttribute("aria-label", "Use example: " + item.title + ". " + item.prompt);
    const art = document.createElement("span");
    art.className = "image-example-art";
    art.innerHTML = item.art;
    const copy = document.createElement("span");
    copy.className = "image-example-copy";
    copy.append(textNode("strong", item.title), textNode("span", item.prompt));
    card.append(art, copy);
    card.onclick = () => {
      if (field.value !== item.prompt) {
        previousDraft = field.value; undo.hidden = false;
      }
      field.value = item.prompt;
      update();
      announce("Example prompt added. Nothing has been generated yet.");
      field.focus();
    };
    grid.append(card);
  }
  examples.append(exHead, exNote, grid);
  form.append(attachment,label,field,actions);
  panel.append(form,undo,options,status,note,examples);
  update(); refreshPhoto();
}
