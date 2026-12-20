"use strict";
function iconButton(id, glyph, label) {
  const button = document.createElement("button");
  button.id = id; button.type = "button"; button.className = "icon-button";
  button.innerHTML = icon(glyph);
  button.setAttribute("aria-label",label); button.title = label;
  return button;
}
function imageComposer(panel) {
  const form = document.createElement("form");
  form.className = "composer image-composer"; form.setAttribute("aria-label","Create an image");
  const label = textNode("label","Image description"); label.htmlFor = "image-description"; label.className = "sr-only";
  const field = document.createElement("textarea");
  Object.assign(field,{id:"image-description",dir:"auto",rows:2,maxLength:1000,placeholder:"Describe an image",value:imageDraft});
  const status = document.createElement("p"); status.id = "image-status"; status.className = "status"; status.setAttribute("role","status"); status.hidden = true;
  const note = textNode("p","Try the demo sign-in flow with this description. This preview does not generate images.");
  note.id = "image-help"; note.className = "panel-note";
  field.setAttribute("aria-describedby",note.id);
  const actions = document.createElement("div"); actions.className = "composer-actions";
  const left = document.createElement("div"), right = document.createElement("div");
  left.className = right.className = "tools";
  const details = document.createElement("details"); details.id = "image-tools"; details.className = "tools-root";
  const plus = document.createElement("summary"); plus.id = "image-plus"; plus.className = "icon-button tool-button";
  plus.innerHTML = icon("add"); plus.setAttribute("aria-label","Image tools"); plus.title = "Image tools";
  const menu = document.createElement("div"); menu.className = "tools-menu";
  const attach = textNode("button","Add reference photo"); attach.type = "button"; attach.className = "nav-item";
  const glyph = document.createElement("i"); glyph.innerHTML = icon("photo"); attach.prepend(glyph);
  const file = document.createElement("input"); file.type = "file"; file.accept = "image/*"; file.hidden = true;
  attach.onclick = () => { details.open = false; plus.focus(); file.click(); };
  menu.append(attach); details.append(plus,menu); left.append(details,file);
  const microphone = iconButton("image-dictate","mic","Dictate image description");
  microphone.setAttribute("aria-pressed","false");
  const send = iconButton("image-send","arrow","Send image description"); send.classList.add("round","primary"); send.type = "submit";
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
    if (imagePhoto) URL.revokeObjectURL(imagePhoto.url);
    imagePhoto = null; file.value = ""; refreshPhoto();
  }
  file.onchange = () => {
    const chosen = file.files?.[0];
    if (!chosen) return;
    if (!/^image\//.test(chosen.type) || chosen.size > 8 * 1024 * 1024) {
      file.value = ""; return announce("Choose an image up to 8 MB.");
    }
    clearReference();
    imagePhoto = {url:URL.createObjectURL(chosen),name:chosen.name};
    refreshPhoto();
    announce("The reference photo stays in this tab and is not carried into the demo workspace.");
  };
  thumb.onerror = () => { clearReference(); announce("This image could not be opened in your browser."); };
  remove.onclick = () => { clearReference(); announce(""); field.focus(); };
  inspect.onclick = () => {
    if (imagePhoto) openDialog("preview",{photoUrl:imagePhoto.url,photoLabel:imagePhoto.name,view:"images",beforeAuth:handoffImageDraft});
  };
  microphone.onclick = () => startDictation(field,microphone,announce,update);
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
    if (!demoAccount) {
      handoffImageDraft();
      return openGuestAuth("#login?view=images",field);
    }
    openDialog("create",{
      text:"Continue into the sample workspace to see this description prefilled. No image will be generated.",
      view:"images",beforeAuth:handoffImageDraft
    });
  };
  form.append(attachment,label,field,actions);
  panel.append(form,status,note);
  update(); refreshPhoto();
}
function handoffImageDraft() {
  previewDraft = imageDraft;
}
