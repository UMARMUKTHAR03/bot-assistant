"use strict";
const referencePageSize = 24;
const referenceById = new Map(referenceManifest.records.map(item=>[item.id,item]));
const referenceTopics = new Map(referenceManifest.categories.map(cat=>[cat.slug,cat]));
const referenceTools = new Map(window.oxygenPluginDirectory.map(item=>[item.id,item]));
// Identity is the exact opaque catalog ID, not a name or inferred affiliation.
// Ignore promotional groupings when a more specific recorded category exists.
const referenceCategoryById = new Map();
for (const category of [...referenceManifest.categories.filter(c=>!["featured","new-and-noteworthy","other"].includes(c.slug)),
                        ...referenceManifest.categories.filter(c=>["featured","new-and-noteworthy","other"].includes(c.slug))]) {
  for(const id of category.order) if(!referenceCategoryById.has(id)) referenceCategoryById.set(id,category.slug);
}

// The audited records carry several promotional categories. Artwork represents
// the real function, not the first marketing/category placement (exact IDs).
const auditedCategoryArt = {
  "plugin_asdk_app_69312da8e4dc81919370cb86fd172b6c":"creativity", // Adobe
  "plugin_asdk_app_69d7f67021c88191bb8aac736eff6cb3":"productivity", // Calendly
  "plugin_connector_1p_ab21a553bfbc81919ea8fd1858e3ffa7":"productivity", // Google Drive fallback
  "plugin_connector_1p_fd0f4f41caa88191a9456514bbffa06d":"productivity", // Outlook Calendar
  "plugin_connector_1p_6bcb5879c73c819196abc70016166099":"communication", // Outlook Email
  "plugin_connector_1p_dca009ae2c848191ae14df3a47c5e7fd":"productivity", // SharePoint
  "plugin_asdk_app_695bfc98071c8191bac7bc479aa27de7":"productivity", // Box
  "plugin_asdk_app_69c18c28f1188191bf5b8445c4ab0a2e":"productivity", // Notion
  "plugin_connector_1p_eba8b52fe53881918408d4b46b957644":"communication", // Teams
  "plugin_asdk_app_69373a13116c819189d046aea1278836":"communication", // Zoom
  "plugin_asdk_app_69b31dc2110c8191b8b47dc98fe5a052":"productivity", // Dropbox
  "plugin_asdk_app_69a1d78e929881919bba0dbda1f6436d":"communication", // Slack
  "plugin_connector_68df33b1a2d081918778431a9cfca8ba":"creativity", // Canva
  "plugin_asdk_app_69fcc3b7582c81918df4ffae40cb7204":"legal", // Docusign
  "plugin_asdk_app_6ae50cc77a088191b57d13ed73b698ca":"sales-curated", // Cloze
  "plugin_asdk_app_697acb8e53d88191bf7a79e62012ae14":"sales-curated", // HubSpot
  "plugin_connector_690ab09fa43c8191bca40280e4563238":"finance", // Stripe
  "plugin_asdk_app_6941e1d349208191b984b93cb344be5b":"business-and-operations", // Gusto
  "plugin_connector_1p_2eb0f69766cc81919c6912b2a2e0755a":"marketing", // Ads Manager
  "plugin_connector_68df038e0ba48191908c8434991bbac2":"creativity", // Figma fallback
  "plugin_asdk_app_69e65c430b3081919aa4d962ab5d1698":"business-and-operations", // Shopify
  "plugin_asdk_app_6947eaa4edd081919561e4ee3a2e5dcc":"creativity", // Wix
  "plugin_asdk_app_6a17ae803744819187a3079d37479dae":"finance", // Mercury
  "plugin_asdk_app_69431e6d26b88191b4029488aeb42f5b":"productivity", // ClickUp fallback
  "plugin_asdk_app_698a340b9230819188ba5a5eea79022d":"sales-curated", // ZoomInfo
  "plugin_asdk_app_6a7c329c161c8191a8df623446a34000":"business-and-operations", // HoneyBook
  "plugin_asdk_app_6a9b5923744081919700d462374ad1b6":"finance", // PayPal
  "plugin_asdk_app_6aaa82fdb2e88191a5125f887f2c29c7":"finance", // Airwallex
};
for (const [id, category] of Object.entries(auditedCategoryArt)) {
  if (referenceById.has(id)) referenceCategoryById.set(id, category);
}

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
function referenceDisplayName(item) {
  const asset=oxygenPluginLogos.get(item.id);
  return asset?.listingLabel || (item.name + (asset?.trademarkSuffix || ""));
}
function catalogAttribution(panel, records) {
  const notices = new Set(records.map(item => oxygenPluginLogos.get(item.id)?.attribution).filter(Boolean));
  for (const value of notices) {
    const text = value === true
      ? "Vercel, the Vercel design, Next.js and related marks, designs and logos are trademarks or registered trademarks of Vercel, Inc. or its affiliates in the US and other countries."
      : value;
    const notice = textNode("p",text);
    notice.className = "panel-note plugin-brand-attribution";
    panel.append(notice);
  }
}
function referenceMark(item) {
  const generic=()=>window.oxygenCategoryMark(item.id,referenceCategoryById.get(item.id));
  const asset=oxygenPluginLogos.get(item.id);
  if (!asset) {const mark=generic();mark.dataset.logoStatus="placeholder";return mark;}
  const mark=document.createElement("span");
  mark.className="provider-mark provider-mark-official";
  mark.setAttribute("aria-hidden","true");
  mark.dataset.provider=item.oxygen || item.id;
  mark.dataset.logoStatus="loading";
  const img=document.createElement("img");
  img.alt="";
  img.addEventListener("load",()=>{mark.dataset.logoStatus=asset.status;},{once:true});
  img.addEventListener("error",()=>{
    const fallback=generic();
    mark.replaceChildren(...fallback.childNodes);
    mark.classList.remove("provider-mark-official");
    mark.classList.add("provider-mark-category");
    mark.dataset.mark="original-category";
    mark.dataset.logoStatus="missing-file";
  },{once:true});
  mark.append(img);
  img.src=asset.path;
  return mark;
}
// Publisher marks are local images on explicit outbound links, never tool or login buttons.
// Only the five reviewed, immutable destinations can receive a click, without a referrer.
const publisherDestinations = new Set(["https://www.mongodb.com/atlas","https://www.framer.com/",
  "https://www.pinecone.io/","https://clickup.com/","https://trello.com/","https://www.airtable.com/"]);
function publisherWebsite(item) {
  const site=oxygenPluginLogos.get(item.id)?.publisherSite;
  return publisherDestinations.has(site) ? site : null;
}
function publisherLogoLink(item,mark) {
  const link=document.createElement("a");
  link.className="publisher-website";
  link.href=publisherWebsite(item);
  link.target="_blank";link.rel="noopener noreferrer";link.referrerPolicy="no-referrer";
  link.setAttribute("aria-label","Visit the publisher website for "+referenceDisplayName(item)+" (opens in a new tab)");
  link.title=link.getAttribute("aria-label");
  link.append(mark);
  return link;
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
  const nav = document.createElement("header"); nav.className = "plugin-detail-navigation";
  const publisherOnly=Boolean(publisherWebsite(item));
  nav.append(back);
  const article = document.createElement("article");
  article.className = "plugin-detail-article";
  const mark = referenceMark(item); mark.classList.add("plugin-detail-mark");
  const header = document.createElement("header"); header.className = "plugin-detail-header";
  const title = textNode("h1",referenceDisplayName(item)); title.id = "panel-title"; title.tabIndex = -1;
  const availability = textNode("p", oxygen ? "Independent directory listing. ChatTPG has a separate tool; this listing does not connect accounts." :
    "Independent directory listing. Not a ChatTPG integration or partnership.");
  if (!oxygen) availability.append(" Connection unavailable in ChatTPG.");
  const copy = document.createElement("div"); copy.append(title,availability);
  header.append(copy);
  const details = document.createElement("section"); details.className = "plugin-detail-support";
  if (publisherOnly) {
    details.append(textNode("h2","Publisher listing"),textNode("p","Visit the publisher’s website in a new tab. This does not connect an account."));
  } else {
    if (!oxygenPluginLogos.has(item.id)) details.append(textNode("p","ChatTPG category illustration."));
    if (item.referenceSummary) details.append(textNode("h2","About this tool"), textNode("p",item.referenceSummary));
    details.append(textNode("h2","ChatTPG support"),textNode("p",oxygen ?
      oxygen.summary + " This preview does not connect either service." :
      (item.referenceDesktopOnly ? "The reference marked this item desktop only. " : "") +
      "For information only. No provider account can be connected here, and no sign-in is needed to read this listing."));
    if (oxygen) {
      details.append(buttonLink("View ChatTPG tool","#?panel=plugins&category=all&tool="+encodeURIComponent(oxygen.id),true));
      if(document.body.dataset.guestAuth && connectorIntentSlugs.has(oxygen.id)){
        const setup=buttonLink("Log in to set up","#login",true);
        setup.id="plugin-detail-login";
        bindGuestConnectorIntent(setup,oxygen.id);
        details.append(setup);
        details.append(textNode("p","After login, ChatTPG opens the selected tool. Connection requires a separate approval and a configured provider."));
      }
    }
  }
  const detailMark=publisherOnly ? publisherLogoLink(item,mark) : mark;
  if (publisherOnly) detailMark.append(textNode("span","Publisher website ↗"));
  article.append(detailMark,header,details);
  catalogAttribution(article,[item]);
  panel.classList.add("plugin-detail-page");
  panel.replaceChildren(nav,article);
  document.title = item.name + (document.body.dataset.guestAuth?" · ChatTPG":" · ChatTPG Preview");
  $("stage").scrollTop = 0;
  title.focus({preventScroll:true});
}
function referenceDirectory(panel) {
  const {slug,query,page} = referenceRoute();
  const cat = referenceTopics.get(slug);
  const allRoute = slug === "all";
  const form = document.createElement("form");
  form.className = "directory-search reference-directory-search";
  form.setAttribute("role","search");
  const label = textNode("label","Search plugins");
  label.className="sr-only"; label.htmlFor="reference-plugins-search";
  const field = document.createElement("input");
  const searchHint = cat ? "Search "+cat.name.toLocaleLowerCase("en")+" plugins" : "Search plugins";
  Object.assign(field,{type:"search",id:"reference-plugins-search",placeholder:searchHint,autocomplete:"off",maxLength:80,value:query});
  field.enterKeyHint="search";
  const search = iconButton("reference-plugins-submit","catalog-search","Search");
  search.type="submit"; search.className="directory-search-action";
  function submitSearch(value) {
    clearTimeout(liveTimer);
    goReference(referencePath(slug,value));
    $("reference-plugins-search").focus();
  }
  let liveTimer = 0;
  form.onsubmit = event=>{event.preventDefault();submitSearch(field.value);};
  form.append(label,field,search);
  const clear=iconButton("reference-plugins-clear","close","Clear search");
  clear.className="directory-search-action directory-clear-action";
  clear.hidden=!field.value;
  field.addEventListener("input",()=>{
    clear.hidden=!field.value;
    clearTimeout(liveTimer);
    liveTimer=setTimeout(()=>{
      if (!field.isConnected) return;
      history.replaceState(history.state,"",referencePath(slug,field.value));
      redrawReference(field.value,1);
    },180);
  });
  clear.onclick=()=>{
    clearTimeout(liveTimer);
    if (query || referenceRoute().query) {
      submitSearch("");
    } else {
      field.value="";
      clear.hidden=true;
      field.focus();
    }
  };
  field.addEventListener("keydown",event=>{
    if (event.key === "Escape" && (field.value || referenceRoute().query) && !event.isComposing && event.keyCode !== 229) {
      event.preventDefault();
      event.stopPropagation();
      clear.click();
    }
  });
  form.append(clear);
  panel.querySelector(".plugin-page-header").append(form);
  const initialOverview=allRoute && !query;
  const categoryNav = document.createElement("nav");
  categoryNav.className="directory-category-links";
  categoryNav.setAttribute("aria-label","Reference category navigation");
  if (!allRoute) categoryNav.append(referenceLink("All reference categories","all"));
  if (categoryNav.childElementCount) panel.append(categoryNav);
  const total = textNode("p",""); total.className="panel-note";
  total.setAttribute("role","status");
  const overviewScope = document.createElement("div"); overviewScope.className="catalog-scope";
  const overviewActions = document.createElement("nav");
  overviewActions.className = "catalog-overview-actions";
  overviewActions.setAttribute("aria-label","Plugins navigation");
  const toolsLink = pluginCategoryLink("ChatTPG tools","", "back-link");
  const backTop = panel.querySelector(":scope > .back-link");
  if (initialOverview && backTop) {
    overviewActions.append(toolsLink,backTop);
    overviewScope.append(total,overviewActions);
    panel.append(overviewScope);
  } else {
    panel.append(total);
  }
  const results = document.createElement("div"); results.id="reference-results";
  panel.append(results); field.setAttribute("aria-controls",results.id);
  const tail = document.createElement("div"); tail.id="reference-tail";
  panel.append(tail);

  function renderCards(title,records,section=null) {
    const wrapper = document.createElement("section"); wrapper.className="directory-section";
    const headingRow = document.createElement("div"); headingRow.className="directory-section-heading";
    const heading=textNode("h2",title); headingRow.append(heading);
    const nextNames=section && ["all-visible","ordered-prefix"].includes(section.coverage)
      ? section.order.slice(section.overview.length,section.overview.length+2).map(id=>referenceTool(id)?.name).filter(Boolean) : [];
    const more=section ? referenceLink(nextNames.length===2
      ? "See "+nextNames[0]+", "+nextNames[1]+", and more" : "See more: "+section.name,section.slug) : null;
    if(more) {
      more.classList.add("directory-see-more");
      more.setAttribute("aria-label","See more: "+section.name);
    }
    const grid=document.createElement("div"); grid.className="directory-grid";
    for(const item of records) {
      const entry=textNode("div","");
      entry.className="reference-directory-entry";
      const card=textNode("a","");
      card.className="directory-card"; card.dataset.tool=item.id;
      card.dataset.slot=(section?.slug || slug)+":"+item.id;
      const where=new URLSearchParams(location.hash.slice(1));
      where.set("tool",item.id);
      where.set("slot",card.dataset.slot);
      const detailHash="#?"+where;
      card.href=detailHash;
      card.setAttribute("aria-label","About reference plugin "+item.name);

      const mark=referenceMark(item); mark.classList.add("directory-icon");
      const copy=document.createElement("span"); copy.className="directory-card-copy";
      const state=referenceTools.has(item.oxygen) ? "Directory listing · Separate ChatTPG tool available" :
        "Service unavailable · Not a ChatTPG integration";
      copy.append(textNode("strong",referenceDisplayName(item)),textNode("small",state));
      const arrow=document.createElement("span"); arrow.setAttribute("aria-hidden","true"); arrow.innerHTML=icon("forward");
      const publisherOnly=Boolean(publisherWebsite(item));
      if (publisherOnly) {
        entry.classList.add("publisher-listing");
        entry.append(publisherLogoLink(item,mark));
        card.append(copy,arrow);
        copy.querySelector("small").textContent="Service unavailable · Publisher listing · Not a ChatTPG integration";
      } else {
        card.append(mark,copy,arrow);
      }
      entry.append(card);
      card.onclick=event=>{
        if (!inPage(event)) return;
        event.preventDefault();
        history.pushState({oxygenPreviewTool:item.id},"",detailHash);
        paintPreviewRoute();
      };
      grid.append(entry);
    }
    wrapper.append(headingRow,grid);
    if(section && !records.length){grid.append(textNode("p","No listing rows saved for this section yet."));}
    if(more) wrapper.append(more);
    results.append(wrapper);
  }
  const normal = str=>str.normalize("NFKC").toLocaleLowerCase("en");
  function redrawReference(activeQuery, activePage) {
    results.replaceChildren();
    tail.replaceChildren();
    panel.querySelectorAll(":scope > .plugin-brand-attribution, #reference-coverage-note").forEach(n=>n.remove());
    const overview=allRoute && !activeQuery.trim();
    panel.classList.toggle("plugin-reference-overview",overview);
    if(overview) {
      const count = referenceById.size.toLocaleString("en");
      total.textContent=count+" listings in "+referenceTopics.size+" categories. Saved directory, not live.";
      const coverage = textNode("p","Directory listings do not connect your accounts.");
      coverage.id="reference-coverage-note";
      coverage.className="panel-note";
      (overviewScope.isConnected ? overviewScope : total).after(coverage);
      const visible = [];
      for(const section of referenceManifest.categories) {
        const items = section.overview.map(referenceTool);
        visible.push(...items);
        renderCards(section.name,items,section);
      }
      catalogAttribution(tail,visible);
      return;
    }
    const terms=normal(activeQuery.trim()).split(/\s+/).filter(Boolean);
    const ordered=cat ? cat.order.map(referenceTool) : referenceManifest.records;
    const snapshot = !cat && Object.hasOwn(referenceManifest.exactQueries,normal(activeQuery.trim()))
      ? referenceManifest.exactQueries[normal(activeQuery.trim())] : null;
    let matching;
    if (snapshot) {
      matching=snapshot.map(referenceTool); // A recorded result order is evidence, not a computed ranking.
    } else if (!terms.length) {
      matching=ordered;
    } else {
      const needle=terms.join(" "), exact=[], partial=[];
      for (const item of ordered) {
        const name=normal(item.name).trim().replace(/\s+/g," ");
        if (name===needle) exact.push(item);
        else if (terms.every(term=>name.includes(term))) partial.push(item);
      }
      matching=exact.concat(partial); // Stable within each group; duplicate names retain their individual IDs.
    }
    const last=Math.max(1,Math.ceil(matching.length/referencePageSize));
    const active=Number.isSafeInteger(activePage)?Math.max(1,Math.min(last,activePage)):1;
    const start=(active-1)*referencePageSize;
    const shown=matching.slice(start,start+referencePageSize);
    total.textContent=matching.length
      ? "Showing "+(start+1)+"–"+(start+shown.length)+" of "+matching.length+" listings."
      : "No matching listings.";
    if(shown.length) renderCards(activeQuery.trim()?"Search results":"Plugins",shown);
    if(last>1) {
      const pager=document.createElement("nav");pager.className="directory-category-links";
      pager.setAttribute("aria-label","Reference catalog pages");
      if(active>1) pager.append(referenceLink("Previous page",slug,activeQuery,active-1));
      const state=textNode("p","Page "+active+" of "+last);state.className="panel-note";pager.append(state);
      if(active<last) pager.append(referenceLink("Next page",slug,activeQuery,active+1));
      tail.append(pager);
    }
    catalogAttribution(tail,shown);
  }
  redrawReference(query,page);
}

function presentTool(entry) {
  modal.dataset.routeTool = entry.id;
  presentDialog({
    title:entry.name,text:entry.detail + (document.body.dataset.guestAuth && connectorIntentSlugs.has(entry.id) ? " Sign in to open this tool. Connection requires separate approval and a configured provider." : " This preview cannot connect services."),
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
  if (category==="ref:all" || category.startsWith("ref:") && referenceTopics.has(category.slice(4))) {
    return referencePath(category.slice(4));
  }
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
  searchBox.setAttribute("role","search");
  const scope=selected?.group ? "ChatTPG "+selected.group.toLowerCase() : "ChatTPG tools";
  const label = textNode("label","Search "+scope); label.className = "sr-only"; label.htmlFor = "guest-plugin-search";
  const field = document.createElement("input");
  Object.assign(field,{id:"guest-plugin-search",type:"search",placeholder:"Search "+scope,dir:"auto",
    value:pluginQueries.get(category) || "",maxLength:80,autocomplete:"off"});
  const clear = iconButton("guest-plugin-clear","close","Clear plugin search");
  clear.className="directory-search-action directory-clear-action";
  const results = document.createElement("div"); results.id = "guest-plugin-results";
  const count = document.createElement("p"); count.className = "panel-note"; count.setAttribute("role","status");
  field.setAttribute("aria-controls",results.id);
  field.enterKeyHint="search";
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
    count.textContent = length ? length + (length === 1 ? " matching tool" : " matching tools") : "No matching "+scope+".";
    if (!length && terms.length) {
      // An independent, opt-in lookup. Do not merge publisher listings with supported tools.
      results.append(referenceLink("Search the recorded plugin catalog instead","all",field.value),
        textNode("p","Catalog listings are informational; they do not add a ChatTPG integration."));
    }
    for (const [group,entries] of groups) appendCards(selected?.group ? "Available tools" : group,entries);
  }
  clear.onclick = () => { field.value = ""; redraw(); field.focus(); };
  field.oninput = redraw;
  field.addEventListener("keydown", event => {
    if (event.key !== "Escape" || !field.value || event.isComposing || event.keyCode === 229) return;
    event.preventDefault(); event.stopPropagation(); clear.click();
  });
  redraw();
}
