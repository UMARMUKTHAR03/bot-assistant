/* ChatTPG's local, user-controlled flashcards. No generated code or automatic provider calls. */
(() => {
"use strict";
const suffix = ".oxygen-flashcards.json";
const api = (action, args={}) => request("/api/workspace", {
    method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({action,...args})
});
function node(tag,text,parent) {
    const element=document.createElement(tag);
    if(text!=null) element.textContent=text;
    if(parent) parent.append(element);
    return element;
}
function button(label,parent,action) {
    const b=node("button",label,parent);b.type="button";b.onclick=action;return b;
}
function decode(raw) {
    const val=JSON.parse(raw);
    if(val?.format!=="oxygen-flashcards-v1"||typeof val.title!=="string"||!Array.isArray(val.cards)||!val.cards.length||val.cards.length>80)
        throw Error("This is not a supported ChatTPG flashcard deck.");
    const cards=val.cards.map(card=>{
        if(typeof card?.question!=="string"||typeof card?.answer!=="string"||!card.question.trim()||!card.answer.trim()||card.question.length>300||card.answer.length>850)
            throw Error("This deck has an invalid card.");
        return {question:card.question,answer:card.answer,learned:card.learned===true};
    });
    return {title:val.title.slice(0,80),cards};
}
window.openStudyCards = async () => {
    const dlg=node("dialog",null,document.body);dlg.className="settings-dialog study-cards-dialog";
    dlg.setAttribute("aria-label","ChatTPG flashcards");
    const header=node("div",null,dlg);header.className="dialog-header-row";
    node("h2","Flashcards",header);
    const close=button("Close",header,()=>dlg.close());
    const summary=node("p","Create or review your own cards. Saving creates a private copy in Space; no model or provider is contacted.",dlg);
    const status=node("p","",dlg);status.setAttribute("role","status");
    const panel=node("section",null,dlg);
    const state={title:"My flashcards",cards:[{question:"",answer:"",learned:false}]};
    let queue=[],current=0,revealed=false,busy=false;
    const originalThread=activeThreadId, originalEpoch=threadEpoch;
    function say(text){status.textContent=text;}
    const alive=()=>dlg.open&&activeThreadId===originalThread&&threadEpoch===originalEpoch;
    const leave=()=>{if(dlg.open)dlg.close()};
    window.addEventListener("threadchange",leave);
    dlg.addEventListener("close",()=>{window.removeEventListener("threadchange",leave);dlg.remove();},{once:true});
    function valid(){
        const title=state.title.trim();
        if(!title||!state.cards.length||state.cards.some(c=>!c.question.trim()||!c.answer.trim())) throw Error("Enter a deck title and both sides of every card.");
        return decode(JSON.stringify({format:"oxygen-flashcards-v1",title,cards:state.cards}));
    }
    async function save(){
        if(busy||!alive())return;
        try{
            const data=valid();
            busy=true;say("Saving a new private copy…");
            const stem=data.title.normalize("NFKD").replace(/[^a-zA-Z0-9]+/g,"-").replace(/^-|-$/g,"").slice(0,40)||"deck";
            const filename=stem+"-"+Date.now()+suffix;
            await api("create",{name:filename,text:JSON.stringify({format:"oxygen-flashcards-v1",...data})});
            if(alive())say("Saved to Space as "+filename+".");
        }catch(err){if(alive())say(err.message||"Could not save deck.");}
        finally{busy=false;}
    }
    function editor(){
        panel.replaceChildren();
        const titleLabel=node("label","Deck title",panel);
        const title=node("input",null,titleLabel);title.value=state.title;title.maxLength=80;
        title.oninput=()=>state.title=title.value;
        state.cards.forEach((card,i)=>{
            const group=node("fieldset",null,panel);
            node("legend","Card "+(i+1),group);
            for(const [key,name,max] of [["question","Question",300],["answer","Answer",850]]){
                const label=node("label",name,group);const field=node("textarea",null,label);
                field.setAttribute("aria-label",name+" "+(i+1));field.maxLength=max;field.rows=2;field.value=card[key];
                field.oninput=()=>{card[key]=field.value;card.learned=false;};
            }
            if(state.cards.length>1)button("Remove card "+(i+1),group,()=>{state.cards.splice(i,1);editor();});
        });
        const actions=node("div",null,panel);actions.className="study-card-actions";
        const add=button("Add card",actions,()=>{if(state.cards.length<80){state.cards.push({question:"",answer:"",learned:false});editor();panel.querySelector("fieldset:last-of-type textarea")?.focus();}});
        add.disabled=state.cards.length>=80;
        button("Review cards",actions,()=>{try{valid();queue=state.cards.map((_,i)=>i).filter(i=>!state.cards[i].learned);if(!queue.length)queue=state.cards.map((_,i)=>i);current=0;revealed=false;review();}catch(err){say(err.message);}});
        button("Save deck copy",actions,()=>void save());
        button("Open saved deck",actions,()=>void listDecks());
    }
    function review(){
        panel.replaceChildren();
        const correct=state.cards.filter(c=>c.learned).length;
        node("p",correct+" of "+state.cards.length+" cards marked learned",panel);
        if(current>=queue.length){
            node("h3","Review complete",panel);
            button("Review again",panel,()=>{state.cards.forEach(c=>c.learned=false);queue=state.cards.map((_,i)=>i);current=0;revealed=false;review();});
        }else{
            const card=state.cards[queue[current]];
            const face=node("div",revealed?card.answer:card.question,panel);face.className="study-card-face";
            face.setAttribute("aria-label",revealed?"Answer":"Question");
            if(!revealed)button("Reveal answer",panel,()=>{revealed=true;review();});
            else{
                button("Again",panel,()=>{card.learned=false;queue.push(queue[current]);current++;revealed=false;review();});
                button("Got it",panel,()=>{card.learned=true;current++;revealed=false;review();});
            }
        }
        button("Edit cards",panel,editor);
        button("Save deck copy",panel,()=>void save());
    }
    async function listDecks(){
        if(busy||!alive())return;
        busy=true;say("Loading your decks…");
        try{
            const data=await api("list");
            if(!alive())return;
            panel.replaceChildren();say("");
            const files=(data.files||[]).filter(f=>f.source==="generated"&&f.name.endsWith(suffix)&&f.size<=100000);
            if(!files.length)node("p","No saved flashcard decks yet.",panel);
            for(const f of files.slice(0,100))button(f.name,panel,async()=>{
                if(busy||!alive())return;
                busy=true;
                try{const result=await api("preview",{id:f.id,source:f.source});const deck=decode(result.text);
                    if(alive()){state.title=deck.title;state.cards=deck.cards;editor();say("Opened saved deck. Edits are saved as a new copy.");}}
                catch(err){if(alive())say(err.message||"Could not open deck.");}
                finally{busy=false;}
            });
            button("Back to editor",panel,editor);
        }catch(err){if(alive())say(err.message||"Could not list decks.");}
        finally{busy=false;}
    }
    dlg.showModal();
    editor();close.focus();
};
})();
