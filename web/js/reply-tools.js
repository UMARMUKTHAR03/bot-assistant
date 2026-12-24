// Signed-in ChatTPG: work with an excerpt and navigate a long conversation.
// Nothing is retained outside this page unless the user explicitly saves a file.
(() => {
    "use strict";
    const node = (tag, label) => {
        const e = document.createElement(tag);
        if (label != null) e.textContent = label;
        return e;
    };
    const button = label => {
        const e = node("button", label);
        e.type = "button";
        return e;
    };
    const header = document.querySelector(".header-actions");
    const trigger = button("Contents");
    trigger.id = "conversation-contents";
    trigger.title = "Conversation contents";
    trigger.setAttribute("aria-label",trigger.title);
    trigger.setAttribute("aria-haspopup","dialog");
    trigger.hidden = true;
    header.prepend(trigger);
    let sections = [], outline = null, note = null, pending = null, raf = 0;
    const controls=node("div");
    controls.id="reply-selection-tools";
    controls.setAttribute("role","group");
    controls.setAttribute("aria-label","Selected reply text");
    controls.hidden=true;
    const quote=button("Quote selection"), save=button("Save selection to Space");
    controls.append(quote,save);document.body.append(controls);
    function dismissSelection() {
        pending=null; controls.hidden=true;
    }
    function validSource() {
        return !["__temp__","__draft__"].includes(activeThreadId) &&
            !threadListData.some(t=>t.id===activeThreadId && t.locked);
    }
    function reviewNote(text, origin) {
        if (!validSource() || !text || note?.open) return;
        const d=node("dialog");
        d.className="ws-dialog reply-note-dialog"; d.setAttribute("aria-labelledby","reply-note-heading");
        const h=node("h2","Save a note to Space");h.id="reply-note-heading";
        const form=node("form"), name=node("input"), area=node("textarea"), cancel=button("Cancel"),
            submit=button("Save note"), status=node("p");
        name.value="Reply note";name.maxLength=120;name.required=true;
        area.value=text; area.required=true;
        const field=(label,element) => {const l=node("label",label);l.append(element);return l;};
        submit.type="submit";submit.className="ws-primary"; status.setAttribute("role","status");
        form.append(field("Note title",name),field("Note text",area),status,cancel,submit);
        let saving=false;
        cancel.onclick=()=>d.close();
        d.oncancel=e=>{ if(saving)e.preventDefault(); };
        d.onclose=()=>{d.remove();if(note===d)note=null;if(origin?.isConnected&&!origin.hidden)origin.focus();};
        form.onsubmit=async e=>{
            e.preventDefault();if(saving)return;
            const title=name.value.trim().replace(/\.txt$/i,""), body=area.value;
            if(!title || /[\\/:\u0000-\u001f]/.test(title)){status.textContent="Enter a title without path separators.";name.focus();return;}
            if(!body.trim()){status.textContent="Enter some text.";area.focus();return;}
            const bytes=new TextEncoder().encode(body);
            if(bytes.length>100000){status.textContent="Select or enter a smaller excerpt (up to 100 KB).";return;}
            // Upload as literal UTF-8 text, not a rendered document. Do not send any
            // source messages, IDs, model history or credentials with this action.
            let binary="";
            for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
            saving=true;cancel.disabled=submit.disabled=true;area.readOnly=name.readOnly=true;
            status.textContent="Saving…";
            try {
                await request("/api/workspace",{method:"POST",headers:{"Content-Type":"application/json"},
                    body:JSON.stringify({action:"upload",name:title+".txt",folder:"",data:btoa(binary)})});
                if(d.open){d.close();showTurnStatus("Saved "+title+".txt to your Space.");}
                window.dispatchEvent(new Event("spacechange"));
            }catch(error){if(d.open)status.textContent=error.message || "Could not save the note.";}
            finally{saving=false;cancel.disabled=submit.disabled=false;area.readOnly=name.readOnly=false;}
        };
        d.append(h,node("p","Review this private text file before saving it. It is not sent as a chat message."),form);
        document.body.append(d);note=d;d.showModal();name.focus();name.select();
    }
    function selection() {
        const sel=window.getSelection();
        if(!sel || sel.rangeCount!==1 || sel.isCollapsed || document.querySelector("dialog[open]")){
            if(!controls.contains(document.activeElement))dismissSelection();
            return;
        }
        const range=sel.getRangeAt(0);
        const parent=n=>n.nodeType===1?n:n.parentElement;
        const body=parent(range.startContainer)?.closest("#messages .message.assistant .message-body");
        if(!body || !body.contains(range.endContainer) || body.closest("[data-streaming-turn]") ||
           range.cloneContents().querySelector("button,input,textarea,select"))return dismissSelection();
        const text=sel.toString().trim();
        if(!text)return dismissSelection();
        const box=range.getBoundingClientRect(), view=document.querySelector("#conversation").getBoundingClientRect();
        if(!box.width || box.bottom<=view.top || box.top>=view.bottom)return dismissSelection();
        pending={text,body,epoch:threadEpoch};
        quote.disabled=input.disabled || text.length>2000;
        quote.title=text.length>2000?"Select up to 2,000 characters to quote":"Use this excerpt in your draft";
        save.hidden=!validSource();controls.hidden=false;
        const height=controls.offsetHeight,width=controls.offsetWidth;
        const top=box.top>height+12?box.top-height-6:Math.min(innerHeight-height-6,box.bottom+6);
        controls.style.top=Math.max(4,top)+"px";
        controls.style.left=Math.max(4,Math.min(innerWidth-width-4,box.left))+"px";
    }
    const schedule=()=>{if(!raf)raf=requestAnimationFrame(()=>{raf=0;selection();});};
    document.addEventListener("selectionchange",schedule);
    document.querySelector("#conversation").addEventListener("scroll",()=>{if(pending)schedule();},{passive:true});
    addEventListener("resize",schedule);
    controls.onpointerdown=e=>{if(e.target.closest("button"))e.preventDefault();};
    const act=fn=>{
        const picked=pending;
        dismissSelection();
        if(!picked || picked.epoch!==threadEpoch || !picked.body.isConnected)return;
        window.getSelection()?.removeAllRanges();fn(picked.text,picked.body);
    };
    quote.onclick=()=>act(text=>{if(!input.disabled && text.length<=2000)replyToMessage(text,true);});
    save.onclick=()=>act((text,body)=>reviewNote(text,body.closest(".message")?.querySelector("[data-save-note]")));
    document.addEventListener("keydown",e=>{
        if(e.key==="Escape" && pending && !document.querySelector("dialog[open]")){dismissSelection();window.getSelection()?.removeAllRanges();}
    });
    function refresh(messages, rows) {
        sections=[];
        for(let i=0;i<messages.length;i++){
            if(messages[i].role!=="assistant" || !messages[i].content || !rows[i])continue;
            const previous=messages[i-1];
            const text=previous?.role==="user"?previous.content:messages[i].content;
            sections.push({row:rows[i], title:String(text||"Response").replace(/\s+/g," ").trim().slice(0,120)});
        }
        trigger.hidden=sections.length<=5;
        if(outline?.open)outline.close();
    }
    trigger.onclick=()=>{
        if(sections.length<=5 || outline?.open)return;
        const d=node("dialog");outline=d;d.className="ws-dialog conversation-contents-dialog";
        d.setAttribute("aria-labelledby","conversation-contents-heading");
        const h=node("h2","Conversation contents");h.id="conversation-contents-heading";
        d.append(h);const list=node("ol");d.append(list);
        let target;
        for(const [i,{row,title}] of sections.entries()){
            const li=node("li"), b=button((i+1)+". "+title);
            b.onclick=()=>{if(row.isConnected)target=row;d.close();};
            li.append(b);list.append(li);
        }
        const end=button("Close");end.onclick=()=>d.close();d.append(end);
        d.onclose=()=>{
            d.remove();if(d===outline)outline=null;
            if(target?.isConnected){target.tabIndex=-1;target.focus({preventScroll:true});target.scrollIntoView({block:"start",behavior:"instant"});}
            else if(!trigger.hidden)trigger.focus();
        };
        d.onkeydown=e=>{
            const opts=[...list.querySelectorAll("button")], idx=opts.indexOf(document.activeElement);
            if(!["Home","End","ArrowDown","ArrowUp"].includes(e.key))return;
            e.preventDefault();
            opts[e.key==="Home"?0:e.key==="End"?opts.length-1:e.key==="ArrowDown"?(idx+1)%opts.length:(idx<=0?opts.length-1:idx-1)].focus();
        };
        document.body.append(d);d.showModal();list.querySelector("button")?.focus();
    };
    window.addEventListener("threadchange",()=>{
        sections=[];trigger.hidden=true;dismissSelection();if(outline?.open)outline.close();if(note?.open)note.close();
    });
    let versionsDialog;
    async function previewVersions(message, opener) {
        const id = message.id, tid = activeThreadId, epoch = threadEpoch;
        if (versionsDialog?.open || !id || !tid || input.disabled) return;
        const dlg=node("dialog");versionsDialog=dlg;dlg.className="ws-dialog prompt-versions-dialog";
        dlg.setAttribute("aria-label","Message versions");
        const heading=node("h2","Message versions"), hint=node("p","Preview just this prompt and its reply. Browsing does not change your chat.");
        const status=node("p");status.setAttribute("role","status");
        const nav=node("div"), prev=button("Previous version"), next=button("Next version");
        const prompt=node("p"), reply=node("p");
        for(const el of [prompt,reply])el.className="prompt-version-excerpt";
        const apply=button("Restore this version"), close=button("Close");
        nav.append(prev,next);
        dlg.append(heading,hint,status,nav,node("h3","Your prompt"),prompt,node("h3","ChatTPG’s reply"),reply,apply,close);
        let current=null, restoring=false, seq=0;
        const alive=()=>dlg.open && activeThreadId===tid && threadEpoch===epoch;
        function controls(busy) {
            prev.disabled=busy||!current||current.version<=1;next.disabled=busy||!current||current.version>=current.total;
            apply.disabled=busy||!current||current.active===current.version;
        }
        async function load(v) {
            const attempt=++seq;controls(true);status.textContent="Loading version…";
            try {
                const q=new URLSearchParams({thread:tid,message:String(id),version:String(v)});
                const result=await request("/api/messages/version-preview?"+q);
                if(!alive()||seq!==attempt)return;
                current=result;prompt.textContent=result.prompt;reply.textContent=result.reply;
                status.textContent="Version "+result.version+" of "+result.total+
                    (result.version===result.active?" · Active":" · Preview")+
                    (result.clipped?" · Reply preview limited to 64,000 characters":"");
                controls(false);
            } catch(e) {
                if(!alive()||seq!==attempt)return;
                current=null;prompt.textContent="";reply.textContent="";status.textContent=e.message;controls(true);
            }
        }
        prev.onclick=()=>current&&load(current.version-1);next.onclick=()=>current&&load(current.version+1);
        apply.onclick=async()=>{
            if(!current||restoring||current.version===current.active||!alive())return;
            restoring=true;controls(true);
            try {
                const result=await request("/api/messages/version",{method:"POST",headers:{"Content-Type":"application/json"},
                    body:JSON.stringify({threadId:tid,messageId:id,version:current.version,expectedActive:current.active})});
                if(!alive())return;
                dlg.close();showHistory(result.messages);
                document.querySelector('[data-prompt-versions="'+id+'"]')?.focus({preventScroll:true});
            } catch(e){if(alive()){status.textContent=e.message;controls(false);}}
            finally{restoring=false;}
        };
        close.onclick=()=>{if(!restoring)dlg.close();};
        dlg.oncancel=e=>{if(restoring)e.preventDefault();};
        dlg.onclose=()=>{dlg.remove();if(versionsDialog===dlg)versionsDialog=null;if(opener.isConnected)opener.focus();};
        document.body.append(dlg);dlg.showModal();close.focus();
        await load(message.activeVersion||1);
    }
    window.addEventListener("threadchange",()=>{if(versionsDialog?.open)versionsDialog.close();});
    let codeDialog;
    function openCodeReader(source, language, opener) {
        if (codeDialog?.open || !opener?.isConnected) return;
        const d=node("dialog");codeDialog=d;d.className="code-reader-dialog";
        d.setAttribute("aria-label","Expanded code");
        const heading=node("h2","Expanded code"), info=node("p"), tools=node("div"), find=node("form"), area=node("textarea");
        const wrap=button("Wrap lines"), copy=button("Copy code"), download=button("Download .txt"), close=button("Close");
        const field=node("input"), previous=button("Previous match"), next=button("Next match"), status=node("p");
        field.type="search";field.maxLength=256;field.placeholder="Find in code";field.setAttribute("aria-label","Find in code (case-sensitive)");
        status.setAttribute("role","status");
        const lineCount=source.split("\n").length, lang=String(language||"Plain text").slice(0,80);
        info.textContent=lang+" · "+lineCount+(lineCount===1?" line":" lines")+" · Read-only";
        tools.append(wrap,copy,download,close);find.append(field,previous,next);
        area.value=source;area.readOnly=true;area.wrap="off";area.spellcheck=false;
        area.setAttribute("aria-label","Code text");wrap.setAttribute("aria-pressed","false");
        d.append(heading,info,tools,find,area,status);
        let at=-1,url;
        function seek(backwards) {
            const needle=field.value;
            if (!needle) return;
            let start;
            if(backwards) {
                start=at>0?source.lastIndexOf(needle,at-1):-1;
                if(start<0) start=source.lastIndexOf(needle);
            } else {
                start=source.indexOf(needle,at<0?0:at+needle.length);
                if(start<0) start=source.indexOf(needle);
            }
            at=start;
            if(start<0){area.setSelectionRange(0,0);status.textContent="No matching text.";return;}
            area.focus({preventScroll:true});area.setSelectionRange(start,start+needle.length);
            // Setting a selection alone does not reveal offscreen rows in every engine.
            // Use a literal-prefix mirror with the textarea's wrapping and font metrics.
            const mirror=node("div");mirror.className="code-reader-caret-mirror";
            const css=getComputedStyle(area);
            mirror.style.width=area.clientWidth+"px";mirror.style.font=css.font;mirror.style.lineHeight=css.lineHeight;
            mirror.style.letterSpacing=css.letterSpacing;mirror.style.padding=css.padding;
            mirror.style.whiteSpace=area.wrap==="off"?"pre":"pre-wrap";mirror.style.overflowWrap=area.wrap==="off"?"normal":"break-word";
            const mark=node("span","|");mirror.append(document.createTextNode(source.slice(0,start)),mark);d.append(mirror);
            const y=mark.offsetTop,x=mark.offsetLeft;mirror.remove();
            area.scrollTop=Math.max(0,y-area.clientHeight/2);if(area.wrap==="off")area.scrollLeft=Math.max(0,x-area.clientWidth/3);
            status.textContent="Match on line "+(source.slice(0,start).split("\n").length)+" of "+lineCount+".";
        }
        field.oninput=()=>{at=-1;previous.disabled=next.disabled=!field.value;area.setSelectionRange(0,0);status.textContent="";};
        previous.disabled=next.disabled=true;previous.onclick=()=>seek(true);next.onclick=()=>seek(false);
        find.onsubmit=e=>{e.preventDefault();seek(false);};
        field.onkeydown=e=>{if(e.key==="Enter"&&!e.isComposing&&e.keyCode!==229){e.preventDefault();seek(e.shiftKey);}};
        wrap.onclick=()=>{area.wrap=area.wrap==="off"?"soft":"off";wrap.setAttribute("aria-pressed",String(area.wrap==="soft"));};
        copy.onclick=async()=>{const ok=await copyMessageText(source,copy);if(d.open)status.textContent=ok?"Code copied.":"Select the code and use your device’s Copy command.";};
        download.onclick=()=>{
            if(!url)url=URL.createObjectURL(new Blob([source],{type:"text/plain;charset=utf-8"}));
            const a=node("a");a.href=url;a.download="oxygen-code.txt";d.append(a);a.click();a.remove();
        };
        close.onclick=()=>d.close();
        d.onclose=()=>{if(url)URL.revokeObjectURL(url);d.remove();if(codeDialog===d)codeDialog=null;if(opener.isConnected)opener.focus({preventScroll:true});};
        document.body.append(d);d.showModal();area.focus({preventScroll:true});
    }
    window.addEventListener("threadchange",()=>{if(codeDialog?.open)codeDialog.close();});
    document.addEventListener("keydown",event=>{
        if(event.defaultPrevented||event.repeat||event.isComposing||event.keyCode===229||event.altKey||
           !(event.ctrlKey||event.metaKey)||!event.shiftKey||
           !(event.code==="Semicolon"||event.key===":"||event.key===";")||
           document.querySelector("dialog[open]")||chatRootEl.hidden||input.disabled||
           activeCall||document.querySelector(".phone-more:not([hidden])"))return;
        if(event.target.matches?.("input,textarea,[contenteditable=true]")&&event.target!==input)return;
        const cards=messageList.querySelectorAll(":scope > li.message.assistant:not([data-streaming-turn]) .message-body .code-block-card");
        if(!cards.length)return;
        const card=cards[cards.length-1], code=card.querySelector("pre > code"), action=card.querySelector("[data-copy-fenced-code]");
        if(!action||!code)return;
        event.preventDefault();
        const epoch=threadEpoch;
        void copyMessageText(code.textContent,action).then(ok=>{if(threadEpoch===epoch)showTurnStatus(ok?"Last code block copied.":"Use the code block’s Copy button or select the text.",!ok);});
    });
    window.oxygenReplyTools={refresh,reviewNote,validSource,previewVersions,openCodeReader};
})();
