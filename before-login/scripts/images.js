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
  form.className = "composer image-composer"; form.setAttribute("aria-label","Oxygen Images preview");
  const label = textNode("label","Image description"); label.htmlFor = "image-description"; label.className = "sr-only";
  const field = document.createElement("textarea");
  Object.assign(field,{id:"image-description",dir:"auto",rows:2,maxLength:1000,placeholder:"Describe an image",value:imageDraft});
  const status = document.createElement("p"); status.id = "image-status"; status.className = "status"; status.setAttribute("role","status"); status.hidden = true;
  const note = textNode("p","Preview only. Your description and reference photo stay in this tab. Image generation and editing are not connected. Continue to see the demo sign-in screen.");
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
  microphone.setAttribute("aria-label","Image dictation unavailable in this preview");
  microphone.title = "Image dictation unavailable in this preview";
  const send = iconButton("image-send","arrow","Continue to demo sign-in"); send.classList.add("round","primary"); send.type = "submit";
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
    }
  ];
  for (const item of samples) {
    const card = document.createElement("button");
    card.type = "button";
    card.className = "image-example-card";
    card.setAttribute("aria-label", item.title + ": " + item.prompt);
    const art = document.createElement("span");
    art.className = "image-example-art";
    art.innerHTML = item.art;
    const copy = document.createElement("span");
    copy.className = "image-example-copy";
    copy.append(textNode("strong", item.title), textNode("span", item.prompt));
    card.append(art, copy);
    card.onclick = () => {
      field.value = item.prompt;
      update();
      announce("Example prompt added. Nothing has been generated yet.");
      field.focus();
    };
    grid.append(card);
  }
  examples.append(exHead, exNote, grid);
  form.append(attachment,label,field,actions);
  panel.append(form,options,status,note,examples);
  update(); refreshPhoto();
}
