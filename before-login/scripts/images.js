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
  form.append(attachment,label,field,actions);
  panel.append(form,options,status,note);
  update(); refreshPhoto();
}
