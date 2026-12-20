"use strict";
const referencePageSize = 24;
const referenceById = new Map(referenceManifest.records.map(item=>[item.id,item]));
const referenceTopics = new Map(referenceManifest.categories.map(cat=>[cat.slug,cat]));
const referenceTools = new Map(window.oxygenPluginDirectory.map(item=>[item.id,item]));

function referenceRoute() {
  const params = new URLSearchParams(location.hash.slice(1));
  const raw = params.get("category") || "";
  return {
    slug: raw.replace(/^ref:/,""),
    query: (params.get("q") || "").slice(0,80),
    page: Number(params.get("page")) || 1
  };
}
function referencePath(slug="all", query="", page=1) {
  const params = new URLSearchParams({panel:"plugins",category:"ref:"+slug});
  if (query.trim()) params.set("q",query.trim());
  if (page > 1) params.set("page",String(page));
  return "#?" + params;
}
function referenceLink(title, slug, query="", page=1) {
  const link = buttonLink(title,referencePath(slug,query,page));
  link.onclick = event => {
    if (!inPage(event)) return;
    event.preventDefault();
    goReference(link.getAttribute("href"));
  };
  return link;
}
function goReference(hash) {
  if (location.hash !== hash) history.pushState({}, "", hash);
  paintPreviewRoute();
}
function referenceTool(id) {
  return referenceById.get(id);
}
function referenceMark(item) {
  const authorized = referenceTools.get(item.oxygen);
  return authorized ? window.oxygenDirectoryMark(authorized,"guest-catalog") :
    window.oxygenDirectoryMark({id:item.id,icon:"info"},"guest-catalog");
}
function presentReferenceTool(item) {
  const panel = $("panel");
  const oxygen = referenceTools.get(item.oxygen);
  const params = new URLSearchParams(location.hash.slice(1));
  panel.dataset.referenceDetailSlot = params.get("slot") || "";
  panel.dataset.referenceDetailTool = item.id;
  params.delete("tool"); params.delete("slot");
  const backHash = "#?" + params;
  const back = buttonLink("‹ Plugins",backHash);
  back.className = "back-link plugin-detail-back";
  back.onclick = event => {
    if (!inPage(event)) return;
    event.preventDefault();
    if (history.state?.oxygenPreviewTool === item.id) history.back();
    else {
      history.replaceState({},"",backHash);
      paintPreviewRoute();
    }
  };
  const authHash = "#login?view=plugins&return=" + encodeURIComponent(location.hash);
  const makeAuthLink = (label,id,primary=false) => {
    const link = buttonLink(label,authHash,primary);
    link.id = id;
    link.onclick = event => {
      if (inPage(event)) history.replaceState({...history.state,oxygenDetailAuthFocus:id},"");
    };
    return link;
  };
  const nav = document.createElement("header"); nav.className = "plugin-detail-navigation";
  nav.append(back,makeAuthLink("Log in","plugin-detail-login"));
  const article = document.createElement("article");
  article.className = "plugin-detail-article";
  const mark = referenceMark(item); mark.classList.add("plugin-detail-mark");
  const header = document.createElement("header"); header.className = "plugin-detail-header";
  const title = textNode("h1",item.name); title.id = "panel-title"; title.tabIndex = -1;
  const availability = textNode("p", oxygen ? "Listed in the reference. Oxygen has a separate limited tool." :
    "Listed in the reference. Not integrated with Oxygen.");
  const copy = document.createElement("div"); copy.append(title,availability);
  const unavailable = textNode("button","Connect unavailable");
  unavailable.type = "button"; unavailable.className = "pill plugin-detail-connect"; unavailable.disabled = true;
  if (oxygen) {
    const connect = makeAuthLink("Connect","plugin-detail-connect",true);
    connect.classList.add("plugin-detail-connect");
    header.append(copy,connect);
  } else header.append(copy,unavailable);
  const details = document.createElement("section"); details.className = "plugin-detail-support";
  if (item.referenceSummary) details.append(textNode("h2","What the reference lists"), textNode("p",item.referenceSummary));
  details.append(textNode("h2","Oxygen support"),textNode("p",oxygen ?
    oxygen.summary + " This preview does not connect either service." :
    (item.referenceDesktopOnly ? "The reference marked this item desktop only. " : "") +
    "This preview cannot connect this tool."));
  if (oxygen) details.append(buttonLink("View Oxygen tool","#?panel=plugins&category=all&tool="+encodeURIComponent(oxygen.id),true));
  article.append(mark,header,details);
  panel.classList.add("plugin-detail-page");
  panel.replaceChildren(nav,article);
  document.title = item.name + " · Oxygen Preview";
  $("stage").scrollTop = 0;
  const returnId = history.state?.oxygenDetailAuthFocus;
  const returnControl = ["plugin-detail-login","plugin-detail-connect"].includes(returnId) ? $(returnId) : null;
  (returnControl || title).focus({preventScroll:true});
}
function referenceDirectory(panel) {
  const {slug,query,page} = referenceRoute();
  const cat = referenceTopics.get(slug);
  const allRoute = slug === "all";
  const form = document.createElement("form");
  form.className = "directory-search reference-directory-search";
  const label = textNode("label","Search reference plugins");
  label.className="sr-only"; label.htmlFor="reference-plugins-search";
  const field = document.createElement("input");
  Object.assign(field,{type:"search",id:"reference-plugins-search",placeholder:"Search recorded plugins",autocomplete:"off",maxLength:80,value:query});
  const search = iconButton("reference-plugins-submit","catalog-search","Search");
  search.type="submit"; search.className="directory-search-action";
  form.onsubmit = event=>{event.preventDefault();goReference(referencePath(slug,field.value));};
  form.append(label,field,search);
  if(query) {
    const clear=referenceLink("Clear search",slug);
    clear.className="directory-search-action directory-clear-action";
    clear.setAttribute("aria-label","Clear search");
    clear.innerHTML=icon("close"); form.append(clear);
  }
  panel.querySelector(".plugin-page-header").append(form);
  const overview=allRoute && !query;
  const categoryNav = document.createElement("nav");
  categoryNav.className="directory-category-links";
  categoryNav.setAttribute("aria-label","Reference category navigation");
  if (!allRoute) categoryNav.append(referenceLink("All reference categories","all"));
  if (categoryNav.childElementCount) panel.append(categoryNav);
  const total = textNode("p",""); total.className="panel-note";
  total.setAttribute("role","status");
  if (overview) {
    const scope = document.createElement("div"); scope.className="catalog-scope";
    scope.append(total,panel.querySelector(":scope > .back-link"));
    panel.append(scope);
  } else panel.append(total);
  const results = document.createElement("div"); results.id="reference-results";
  panel.append(results); field.setAttribute("aria-controls",results.id);

  function renderCards(title,records,section=null) {
    const wrapper = document.createElement("section"); wrapper.className="directory-section";
    const headingRow = document.createElement("div"); headingRow.className="directory-section-heading";
    const heading=textNode("h2",title); headingRow.append(heading);
    const more=section ? referenceLink("See more: "+section.name,section.slug) : null;
    if(more) more.classList.add("directory-see-more");
    const grid=document.createElement("div"); grid.className="directory-grid";
    for(const item of records) {
      const card=textNode("button","");
      card.type="button"; card.className="directory-card"; card.dataset.tool=item.id;
      card.dataset.slot=(section?.slug || slug)+":"+item.id;
      card.setAttribute("aria-label","About reference plugin "+item.name);

      const mark=referenceMark(item); mark.classList.add("directory-icon");
      const copy=document.createElement("span"); copy.className="directory-card-copy";
      const state=referenceTools.has(item.oxygen) ? "Limited Oxygen tool available" :
        item.referenceDesktopOnly ? "Desktop only in reference · Not integrated" : "Not integrated with Oxygen";
      copy.append(textNode("strong",item.name),textNode("small",state));
      const arrow=document.createElement("span"); arrow.setAttribute("aria-hidden","true"); arrow.innerHTML=icon("forward");
      card.append(mark,copy,arrow); grid.append(card);
      card.onclick=()=>{
        const where=new URLSearchParams(location.hash.slice(1));
        where.set("tool",item.id);
        where.set("slot",card.dataset.slot);
        history.pushState({oxygenPreviewTool:item.id},"","#?"+where);
        paintPreviewRoute();
      };
    }
    wrapper.append(headingRow,grid);
    if(more) wrapper.append(more);
    results.append(wrapper);
  }
  const normal = str=>str.normalize("NFKC").toLocaleLowerCase("en");
  if(allRoute && !query) {
    total.textContent="Partial reference snapshot · "+referenceManifest.categories.length+" categories. Verified names only.";
    for(const section of referenceManifest.categories) renderCards(section.name,section.overview.map(referenceTool),section);
    return;
  }
  const terms=normal(query.trim()).split(/\s+/).filter(Boolean);
  const ordered=cat ? cat.order.map(referenceTool) : referenceManifest.records;
  const snapshot = !cat && Object.hasOwn(referenceManifest.exactQueries,normal(query.trim()))
    ? referenceManifest.exactQueries[normal(query.trim())] : null;
  const matching=snapshot ? snapshot.map(referenceTool) : ordered.filter(item=>terms.every(t=>normal(item.name).includes(t)));
  const last=Math.max(1,Math.ceil(matching.length/referencePageSize));
  const active=Number.isSafeInteger(page)?Math.max(1,Math.min(last,page)):1;
  const start=(active-1)*referencePageSize;
  const shown=matching.slice(start,start+referencePageSize);
  total.textContent=matching.length
    ? "Showing "+(start+1)+"–"+(start+shown.length)+" of "+matching.length+" recorded reference items."
    : "No match in this recorded subset. This does not mean the official catalog has no match.";
  if(snapshot) {
    total.textContent+=" This is a saved snapshot of the signed-out search, not a live lookup.";
  } else if(cat?.coverage==="all-visible") {
    total.textContent+=" This category preserves all cards shown in the audited reference view.";
  } else if(cat?.coverage==="ordered-prefix") {
    total.textContent+=" The reference showed "+cat.observedExpanded+" cards. This ordered sample includes only the first "+cat.order.length+".";
  } else if (cat && cat.observedExpanded > cat.order.length) {
    total.textContent+=" The reference category displayed "+cat.observedExpanded+" cards in our audit. This sample keeps the overview order and adds verified names; it is not the full expanded list.";
  } else if (cat && !cat.observedExpanded) {
    total.textContent+=" This category is a partial record.";
  }
  if(shown.length) renderCards(query?"Search results":"Verified category samples",shown);
  if(last>1) {
    const pager=document.createElement("nav");pager.className="directory-category-links";
    pager.setAttribute("aria-label","Reference catalog pages");
    if(active>1) pager.append(referenceLink("Previous page",slug,query,active-1));
    const state=textNode("p","Page "+active+" of "+last);state.className="panel-note";pager.append(state);
    if(active<last) pager.append(referenceLink("Next page",slug,query,active+1));
    panel.append(pager);
  }
}

function presentTool(entry) {
  modal.dataset.routeTool = entry.id;
  presentDialog({
    title:entry.name,text:entry.detail + " This preview cannot connect services.",
    mark:window.oxygenDirectoryMark(entry,"guest-catalog"),view:"plugins",plugin:entry.id
  });
}
function closeTool(event) {
  if (!modal.open || currentPanel() !== "plugins") return;
  const id = new URLSearchParams(location.hash.slice(1)).get("tool");
  if (!id || (!window.oxygenPluginDirectory.some(t => t.id === id) && !referenceTool(id))) return;
  event.preventDefault();
  if (history.state?.oxygenPreviewTool === id) history.back();
  else {
    const params = new URLSearchParams(location.hash.slice(1)); params.delete("tool"); params.delete("slot");
    history.replaceState({}, "", "#?" + params);
    paintPreviewRoute();
  }
}
modal.addEventListener("cancel",closeTool);
modal.querySelector(".dialog-close").addEventListener("submit",closeTool);
function pluginPath(category = "") {
  return "#?panel=plugins" + (Object.hasOwn(pluginCategories,category) ? "&category=" + encodeURIComponent(category) : "");
}
function pluginCategoryLink(text, category, className = "") {
  const link = textNode("a",text);
  link.href = pluginPath(category);
  link.className = className;
  link.onclick = event => { if (inPage(event)) { event.preventDefault(); navigate("plugins",category); } };
  return link;
}
function pluginDirectory(panel, category) {
  if (category.startsWith("ref:")) { referenceDirectory(panel); return; }
  const selected = pluginCategories[category];
  const catalog = window.oxygenPluginDirectory.filter(entry => !selected?.group || entry.group === selected.group);
  const searchBox = document.createElement("div"); searchBox.className = "directory-search";
  const label = textNode("label","Search plugins"); label.className = "sr-only"; label.htmlFor = "guest-plugin-search";
  const field = document.createElement("input");
  Object.assign(field,{id:"guest-plugin-search",type:"search",placeholder:"Search plugins",dir:"auto",
    value:pluginQueries.get(category) || "",maxLength:80,autocomplete:"off"});
  const clear = iconButton("guest-plugin-clear","close","Clear plugin search");
  clear.className="directory-search-action directory-clear-action";
  const results = document.createElement("div"); results.id = "guest-plugin-results";
  const count = document.createElement("p"); count.className = "panel-note"; count.setAttribute("role","status");
  field.setAttribute("aria-controls",results.id);
  searchBox.append(label,field,clear);
  panel.querySelector(".plugin-page-header").append(searchBox);
  if (!category) {
    const navigation = document.createElement("nav");
    navigation.className = "directory-category-links";
    navigation.setAttribute("aria-label","Plugin categories");
    for (const [slug,descriptor] of Object.entries(pluginCategories)) {
      if (descriptor.group && catalog.some(item => item.group === descriptor.group)) {
        navigation.append(pluginCategoryLink(descriptor.title,slug,"pill"));
      }
    }
    navigation.append(referenceLink("Browse verified reference names","all"));
    panel.append(navigation);
  }
  panel.append(count,results);
  function appendCards(group,entries,preview = false) {
    const section = document.createElement("section"); section.className = "directory-section";
    const heading = textNode("h2",group), headingRow = document.createElement("div"), grid = document.createElement("div");
    headingRow.className = "directory-section-heading"; grid.className = "directory-grid";
    headingRow.append(heading);
    const more = preview ? pluginCategoryLink("See more","all","pill directory-see-more") : null;
    section.append(headingRow,grid);
    if(more) section.append(more);
    results.append(section);
    for (const entry of entries) {
      const button = textNode("button",""); button.type = "button"; button.className = "directory-card"; button.setAttribute("aria-label","About " + entry.name);
      const badge = window.oxygenDirectoryMark(entry,"guest-catalog"); badge.classList.add("directory-icon");
      const name = textNode("strong",entry.guestName || entry.name), info = textNode("span",entry.summary), kind = textNode("small",entry.kind);
      const copy = document.createElement("span"); copy.className = "directory-card-copy"; copy.append(name,info,kind);
      const arrow = document.createElement("span"); arrow.innerHTML = icon("forward");
      button.append(badge,copy,arrow); grid.append(button);
      button.dataset.tool = entry.id;
      button.setAttribute("aria-haspopup","dialog");
      button.onclick = () => {
        const where = new URLSearchParams(location.hash.slice(1));
        where.set("tool",entry.id);
        history.pushState({oxygenPreviewTool:entry.id}, "", "#?" + where);
        presentTool(entry);
      };
    }
  }
  function redraw() {
    pluginQueries.set(category,field.value);
    const terms = field.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    results.replaceChildren(); clear.hidden = !field.value;
    if (!category && !terms.length) {
      const extra = catalog.length > PLUGIN_PREVIEW_COUNT;
      count.textContent = extra ? "Showing " + PLUGIN_PREVIEW_COUNT + " of " + catalog.length + " supported tools" : catalog.length + " supported tools";
      if (catalog.length) appendCards("Featured tools",catalog.slice(0,PLUGIN_PREVIEW_COUNT),extra);
      return;
    }
    const groups = new Map();
    for (const entry of catalog) {
      const searchable = [entry.name,entry.summary,entry.detail,entry.group].join(" ").toLowerCase();
      if (!terms.every(term => searchable.includes(term))) continue;
      if (!groups.has(entry.group)) groups.set(entry.group,[]);
      groups.get(entry.group).push(entry);
    }
    const length = Array.from(groups.values()).reduce((total, entries) => total + entries.length,0);
    count.textContent = length ? length + (length === 1 ? " matching tool" : " matching tools") : "No matching Oxygen plugins. Try a tool name or clear the search.";
    for (const [group,entries] of groups) appendCards(selected?.group ? "Available tools" : group,entries);
  }
  clear.onclick = () => { field.value = ""; redraw(); field.focus(); };
  field.oninput = redraw;
  redraw();
}
