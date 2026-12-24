(() => {
"use strict";
const $ = selector => document.querySelector(selector);
const space = $("#space-view"), coding = $("#coding-view");
const api = (action, args={}) => request('/api/workspace', {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({action,...args})});
const guard = fn => async (...args) => {try {return await fn(...args)} catch(e) {alert(e.message)}};
function el(tag, text, parent, cls) {
    const item=document.createElement(tag);
    if(text!=null)item.textContent=text;
    if(cls)item.className=cls;
    parent?.append(item);
    return item;
}
function btn(parent,label,click,title=label,cls=''){
    const b=el('button',label,parent,cls);
    b.title=title;
    b.setAttribute('aria-label',title);
    b.onclick=guard(click);
    return b;
}
function select(parent,items,title,cb){
    const s=el('select',null,parent);
    s.setAttribute('aria-label',title);
    items.forEach(item=>s.add(new Option(item,item)));
    s.onchange=guard(()=>cb(s.value));
    return s;
}
function modal(title){
    const d=el('dialog',null,document.body,'ws-dialog');
    const h=el('header',null,d);
    el('strong',title,h);
    btn(h,'×',()=>d.close(),'Close');
    d.onclose=()=>d.remove();
    d.showModal();
    return d;
}
const categories=['Suggested','Favorites','Images','All','Spaces','Pages','Slides','Sheets','Sites','Audio','Videos','Trash'];
let state={files:[],folders:[]},trash={files:[],retentionDays:30},category='Suggested',folder='',grid=false,order='Recently modified',q='',imageOrigin='all',fileOrigin='all';
let listSerial=0,loadState='idle';
const ext=f=>f.name.split('.').pop().toLowerCase();
function kind(f){
    if(/^(pptx)$/.test(ext(f)))return 'Slides';
    if(/^(csv|xlsx|tsv)$/.test(ext(f)))return 'Sheets';
    if(/^(html|htm)$/.test(ext(f)))return 'Sites';
    if(/^(jpg|jpeg|png|bmp|webp|gif)$/.test(ext(f)))return 'Images';
    if(/^(mp4|mov|avi|mkv|webm)$/.test(ext(f)))return 'Videos';
    if(/^(wav|mp3|ogg|aac|flac|m4a|wma)$/.test(ext(f)))return 'Audio';
    return 'Pages';
}
const fileKey=f=>({id:f.id,source:f.source,folder:f.folder||''});
function show(view){
    if(typeof closeMobileSidebar==='function')closeMobileSidebar();
    closeSpaceView();
    $('.chat').hidden=true;
    view.hidden=false;
}
space.innerHTML='<header><h2>Space</h2><input type="search" placeholder="⚲  Search" aria-label="Search files"></header><nav></nav><div class="ws-results"></div>';
const header=space.querySelector('header'),nav=space.querySelector('nav'),results=space.querySelector('.ws-results');
const search=header.querySelector('input');
search.oninput=()=>{q=search.value;if(loadState==='ready')render()};
btn(header,'＋ Create',()=>createMenu(),'Create','ws-primary');
btn(header,'×',()=>closeSpaceView(),'Back to chat');
const tabs=el('div',null,nav,'ws-tabs');
for(const c of categories)btn(tabs,c,async()=>{category=c;folder='';imageOrigin='all';fileOrigin='all';syncControls();if(c==='Trash'||loadState!=='ready')await loadView();else render()});
const imageFilter=el('select',null,nav,'ws-image-source');
imageFilter.setAttribute('aria-label','Image source');
for(const [value,label] of [['all','All images'],['created','Your creations'],['uploaded','Uploads'],['unknown','Source unknown']])
    imageFilter.add(new Option(label,value));
imageFilter.hidden=true;
imageFilter.onchange=()=>{imageOrigin=imageFilter.value;if(loadState==='ready')render()};
const imageKind=f=>['created','uploaded'].includes(f.fileKind)?f.fileKind:'unknown';
const imageLabel=f=>({created:'Created',uploaded:'Uploaded',unknown:'Source unknown'})[imageKind(f)];
const sourceFilter=el('select',null,nav,'ws-file-source');
sourceFilter.setAttribute('aria-label','File source');
for(const [value,label] of [['all','All sources'],['created','Created'],['uploaded','Uploaded'],['unknown','Source unknown']])
    sourceFilter.add(new Option(label,value));
sourceFilter.onchange=()=>{fileOrigin=sourceFilter.value;if(loadState==='ready')render()};

btn(nav,'≡',()=>{
    const d=modal('Sort files');
    for(const x of ['Recently modified','Last opened','Name','Size','Oldest'])btn(d,x,()=>{order=x;d.close();render()});
},'Sort');
const gridBtn=btn(nav,'⊞',()=>{grid=true;render()},'Grid view');
const listBtn=btn(nav,'☷',()=>{grid=false;render()},'List view');
function syncControls(){
    Array.from(tabs.children).forEach(b=>{
        const active=b.textContent===category;b.classList.toggle('chosen',active);b.setAttribute('aria-pressed',String(active));
    });
    listBtn.classList.toggle('chosen',!grid);
    gridBtn.classList.toggle('chosen',grid);
    listBtn.setAttribute('aria-pressed',String(!grid));gridBtn.setAttribute('aria-pressed',String(grid));
    results.classList.toggle('grid',grid && category!=='Trash');
    imageFilter.hidden=category!=='Images';imageFilter.value=imageOrigin;
    sourceFilter.hidden=category==='Images'||category==='Trash'||(category==='Spaces'&&!folder);
    sourceFilter.value=fileOrigin;
}
function render(){
    syncControls();
    if(loadState!=='ready')return;
    results.replaceChildren();
    const match=s=>s.toLowerCase().includes(q.toLowerCase());
    if(category==='Trash'){
        el('p','Restore items for up to '+trash.retentionDays+' days. Expired items are removed on Space access or workspace startup. Trash still uses storage; restoring does not recreate project links. Limit: '+trash.maxFiles+' files / '+Math.round(trash.maxBytes/1024/1024)+' MiB.',results,'ws-trash-note');
        if(trash.lockedCount)el('p',trash.lockedCount+' item(s) from locked chats are hidden. Unlock the original chat to manage them. They still expire on schedule.',results,'ws-trash-note');
        if(trash.files.length)btn(results,'Empty Trash',async()=>{
            if(!confirm('Permanently delete all '+trash.files.length+' visible items in Trash? Items from locked chats remain hidden. This cannot be undone.'))return;
            await api('trash-empty',{confirm:true});await refresh();
        });
        const shown=trash.files.filter(f=>match(f.name));
        if(!shown.length)el('p',q?'No matching Trash items.':trash.lockedCount?'No visible Trash items.':'Trash is empty.',results);
        for(const f of shown){
            const row=el('div',null,results,'ws-project-file');
            const detail=el('span',f.name,row);
            el('small',Math.ceil(f.size/1024)+' KB · Restore until '+new Date(f.expiresAt).toLocaleDateString(),detail);
            btn(row,'Restore',async()=>{
                if(!confirm('Restore '+f.name+'? Previous project and page links will not be restored.'))return;
                await api('trash-restore',{id:f.id,source:f.source,confirm:true});
                await refresh();
            },'Restore '+f.name);
            btn(row,'Delete forever',async()=>{
                if(!confirm('Permanently delete '+f.name+'? This cannot be undone.'))return;
                await api('trash-delete',{id:f.id,source:f.source,confirm:true});await refresh();
            },'Delete forever '+f.name);
        }
        return;
    }
    if(category==='Spaces'&&!folder){
        state.folders.filter(match).forEach(name=>btn(results,'▱  '+name,()=>{folder=name;render()}));
    }else{
        if(folder)btn(results,'‹ Spaces  /  '+folder,()=>{folder='';render()});
        const files=state.files.filter(f=>match(f.name)&&(folder?f.folder===folder:
            category==='Suggested'?Boolean(f.openedAt):category==='Favorites'?f.favorite===true:['All',kind(f)].includes(category)) &&
            (category==='Images'?(imageOrigin==='all'||imageKind(f)===imageOrigin):(fileOrigin==='all'||imageKind(f)===fileOrigin)));
        const opened=f=>Date.parse(f.openedAt)||0;
        files.sort((a,b)=>category==='Suggested'||order==='Last opened'?opened(b)-opened(a):
            order==='Name'?a.name.localeCompare(b.name):order==='Size'?b.size-a.size:
            (order==='Oldest'?1:-1)*(Date.parse(a.modified)-Date.parse(b.modified)));
        if(category==='Suggested' && files.length)el('p','Recently opened',results,'ws-recent-title');
        for(const f of files){
            const row=el('div',null,results,'ws-row');
            const open=btn(row,'',()=>preview(f),f.name,'ws-file-open');
            el('b',ext(f).slice(0,5).toUpperCase(),open);
            const detail=el('span',f.name,open);
            el('small',[kind(f),imageLabel(f),f.folder,new Date(f.modified).toLocaleDateString()].filter(Boolean).join(' · '),detail);
            el('small','You  ·  '+Math.ceil(f.size/1024)+' KB',row);
            const controls=el('div',null,row,'ws-row-controls');
            const favorite=btn(controls,f.favorite?'★':'☆',async()=>{await api('favorite',{...fileKey(f),favorite:!f.favorite});await changed();},(f.favorite?'Remove favorite ':'Favorite ')+f.name,'ws-file-favorite');
            favorite.setAttribute('aria-pressed',String(f.favorite===true));
            btn(controls,'•••',()=>preview(f,true),'More options for '+f.name,'ws-file-options');
        }
    }
    if(!results.childElementCount){
        const empty=el('div',null,results,'ws-empty');
        el('span','▤',empty);
        el('p',q?'No results':category==='Suggested'?'No recently opened files yet':category==='Favorites'?'No favorite files yet':'No '+(category==='All'?'files':category.toLowerCase())+' yet',empty);
        if(!q && (category==='Images'?imageOrigin==='all':fileOrigin==='all')){
            if(['Suggested','Favorites'].includes(category))btn(empty,'Browse all files',()=>{category='All';render()});
            else btn(empty,category==='Spaces'?'＋ Create space':'＋ Create',()=>category==='Spaces'?newFolder():createMenu());
        }
    }
}
async function refresh(){
    const serial=++listSerial, requestedCategory=category;
    const freshState=await api('list');
    const freshTrash=requestedCategory==='Trash'?await api('trash-list'):null;
    if(serial!==listSerial)return false;
    state=freshState;
    if(freshTrash)trash=freshTrash;
    loadState='ready';
    results.removeAttribute('role');
    results.removeAttribute('aria-busy');
    if(!space.hidden)render();
    return true;
}
async function loadView(){
    loadState='loading';
    syncControls();
    results.setAttribute('role','status');
    results.setAttribute('aria-busy','true');
    results.replaceChildren();
    el('p','Loading files…',results,'ws-load-state');
    const expectedSerial=listSerial+1;
    try{await refresh();}
    catch(error){
        if(expectedSerial!==listSerial||space.hidden||workspaceSessionBlocked)return;
        loadState='error';
        results.removeAttribute('aria-busy');
        results.replaceChildren();
        el('p','Could not load Space: '+error.message,results,'ws-load-state');
        btn(results,'Retry',()=>loadView());
    }
}
async function changed(){
    await refresh();
    window.dispatchEvent(new Event('spacechange'));
}
window.openSpaceView=guard(async target=>{
    if(categories.includes(target)){
        category=target;imageOrigin='all';fileOrigin='all';
        folder=q=search.value='';
    }
    show(space);
    await loadView();
});
async function newFolder(){
    const name=prompt('Name your space');
    if(!name?.trim())return;
    await api('folder',{folder:name.trim()});
    category='Spaces';folder='';await changed();
}
function createMenu(){
    const d=modal('Create');
    d.classList.add('ws-create-menu');
    const group=(heading,items)=>{
        el('p',heading,d,'ws-create-group');
        for(const [label,fmt] of items)btn(d,label,()=>{d.close();return fmt==='upload'?upload():fmt?editor(fmt):newFolder()});
    };
    group('Create a file',[['Page','docx'],['Slides','pptx'],['Sheet','xlsx'],['Site','html'],['PDF','pdf'],['Markdown','md'],['Text','txt'],['CSV','csv'],['JSON','json']]);
    group('Organize and upload',[['Space',''],['Upload file','upload']]);
}
function editor(fmt,original='',body=''){
    const d=modal('Create '+fmt.toUpperCase());
    const name=el('input',null,d);
    name.placeholder='File name';
    name.value=original;
    const area=el('textarea',null,d);
    area.placeholder=fmt==='xlsx'?'CSV rows, e.g. Price,Quantity,Total\n10,2,=A2*B2':fmt==='pptx'?'Start each slide with ## Title':'Enter content';
    area.value=body;
    const save=btn(d,original?'Save a copy':'Create',async()=>{
        if(!name.value.trim())return name.focus();
        const filename=name.value.trim().replace(new RegExp('[.]'+fmt+'$','i'),'')+'.'+fmt;
        save.disabled=true;
        try{
            await api('create',{name:filename,text:area.value,folder});
            d.close();category=folder?'Spaces':'All';q=search.value='';await changed();
        }finally{save.disabled=false}
    },'Save document','ws-primary');
}
function upload(){
    const i=el('input');i.type='file';i.multiple=true;
    i.onchange=guard(async()=>{
        for(const f of i.files){
            if(f.size>25*1024*1024)throw new Error('Maximum file size is 25 MiB.');
            const data=await new Promise((resolve,reject)=>{
                const reader=new FileReader();
                reader.onload=()=>resolve(reader.result.split(',')[1]);
                reader.onerror=reject;reader.readAsDataURL(f);
            });
            await api('upload',{name:f.name,data,folder});
        }
        category=folder?'Spaces':'All';await changed();
    });
    i.click();
}
window.uploadSpaceFile=upload;
async function asFile(f){
    const response=await api('download',fileKey(f));
    const bytes=Uint8Array.from(atob(response.data),c=>c.charCodeAt(0));
    return new File([bytes],f.name,{type:f.mime});
}
window.pickSpaceFile=guard(async callback=>{
    await refresh();
    const d=modal('Add from Space');
    const searchBox=el('input',null,d);
    searchBox.type='search'; searchBox.placeholder='Search saved files';
    searchBox.setAttribute('aria-label','Search saved files');
    const matches=el('div',null,d);
    let busy=false;
    function renderPicker(){
        matches.replaceChildren();
        const term=searchBox.value.toLowerCase();
        const filtered=state.files.filter(f=>f.name.toLowerCase().includes(term));
        if(!filtered.length)el('p',term?'No matching files.':'No files yet.',matches);
        for(const f of filtered)btn(matches,f.name,async()=>{
            if(busy)return;
            busy=true;
            try{
                const selected=await asFile(f);
                if(!d.open)return;
                d.close();return callback(selected);
            }finally{busy=false;}
        });
    }
    searchBox.oninput=renderPicker;
    btn(d,'Cancel',()=>d.close());
    renderPicker();
});
// Project links are not attachments. Only the Attach action reads bytes into
// a chat draft; linking and unlinking never delete the original Library file.
window.openProjectFiles=guard(async (project, callback=null)=>{
    if(!project?.id)return;
    const projectId=project.id;
    const d=modal("Project files — "+project.name);
    el('p','Project sources are private links to Space files. Uploads save a private Space copy. Removing a link does not delete the file. Only Attach adds a file to your message.',d);
    const status=el('p','',d);status.setAttribute('role','status');
    const searchBox=el('input',null,d);
    searchBox.type='search';searchBox.placeholder='Search project files';
    searchBox.setAttribute('aria-label','Search project files');
    const rows=el('div',null,d);
    const chooser=el('div',null,d);chooser.hidden=true;
    let files=[],busy=false;
    const key=f=>({projectId,id:f.id,source:f.source});
    const run=fn=>async()=>{
        if(busy || !d.open)return;
        busy=true;
        try{status.textContent="";await fn()}
        catch(e){status.textContent=e.message}
        finally{busy=false}
    };
    async function refreshProject(){
        files=(await api('project-files',{projectId})).files;
        if(d.open)renderProject();
    }
    async function downloadScoped(f){
        const response=await api('project-file-download',key(f));
        const bytes=Uint8Array.from(atob(response.data),c=>c.charCodeAt(0));
        return new File([bytes],response.name,{type:response.mime});
    }
    function renderProject(){
        rows.replaceChildren();
        const term=searchBox.value.toLowerCase();
        const found=files.filter(f=>f.name.toLowerCase().includes(term));
        if(!found.length)el('p',term?'No matching project files.':'No files linked yet.',rows);
        for(const f of found){
            const row=el('div',null,rows,'ws-project-file');
            el('span',f.name+' · '+Math.ceil(f.size/1024)+' KB',row);
            if(callback)btn(row,'Attach',run(async()=>{
                const selected=await downloadScoped(f);
                if(!d.open)return;
                d.close();
                return callback(selected);
            }),"Attach "+f.name);
            btn(row,'Preview',run(async()=>{
                const result=await api('project-file-preview',key(f));
                if(!d.open)return;
                const preview=modal(f.name);
                if(typeof result.text==='string'){
                    el('pre',result.text,preview);
                }else{
                    const playerType={Images:'img',Videos:'video',Audio:'audio'}[kind(f)];
                    if(!playerType){el('p','Preview not available. Download the file instead.',preview);return;}
                    const file=await downloadScoped(f);
                    if(!preview.open)return;
                    const url=URL.createObjectURL(file);
                    const player=el(playerType,null,preview);player.src=url;player.controls=true;
                    preview.addEventListener('close',()=>URL.revokeObjectURL(url),{once:true});
                }
            }),"Preview "+f.name);
            btn(row,'Download',run(async()=>{
                const file=await downloadScoped(f);
                if(!d.open)return;
                const url=URL.createObjectURL(file);
                const a=el('a');a.href=url;a.download=file.name;a.click();
                setTimeout(()=>URL.revokeObjectURL(url),1000);
            }),"Download "+f.name);
            btn(row,'Remove link',run(async()=>{
                await api('project-file-remove',key(f));await refreshProject();
            }),"Remove link to "+f.name);
        }
    }
    searchBox.oninput=renderProject;
    btn(d,'Upload a project file',()=>{
        if(busy || !d.open)return;
        const picker=el('input');picker.type='file';
        picker.onchange=run(async()=>{
            const file=picker.files[0];
            if(!file)return;
            if(file.size>25*1024*1024)throw Error('Maximum file size is 25 MiB.');
            const data=await new Promise((resolve,reject)=>{
                const reader=new FileReader();
                reader.onload=()=>resolve(reader.result.split(',')[1]);
                reader.onerror=reject;reader.readAsDataURL(file);
            });
            if(!d.open)return;
            await api('project-file-upload',{projectId,name:file.name,data});
            await refreshProject();
            status.textContent="File uploaded and linked. Not attached to chat.";
        });
        picker.click();
    });
    btn(d,'Link saved file from Space',run(async()=>{
        const library=(await api('list')).files;
        if(!d.open)return;
        chooser.hidden=false;chooser.replaceChildren();
        el('p','Choose a file from your private Space. This creates a project link; it does not attach or send anything.',chooser);
        const filter=el('input',null,chooser);
        filter.type='search';filter.placeholder='Search Space files';filter.setAttribute('aria-label','Search Space files');
        const options=el('div',null,chooser);
        const renderLibrary=()=>{
            options.replaceChildren();
            const found=library.filter(f=>!files.some(p=>p.id===f.id && p.source===f.source)
                && f.name.toLowerCase().includes(filter.value.toLowerCase()));
            if(!found.length)el('p','No matching unlinked files.',options);
            for(const f of found)btn(options,"Link "+f.name,run(async()=>{
                await api('project-file-add',key(f));chooser.hidden=true;await refreshProject();
            }));
        };
        filter.oninput=renderLibrary;renderLibrary();
        btn(chooser,'Cancel linking',()=>{chooser.hidden=true});
        filter.focus();
    }));
    btn(d,'Close',()=>d.close());
    await refreshProject();
});
async function draftEditor(f){
    let current=await api('draft-open',fileKey(f));
    const d=modal('Edit original — '+current.name);
    el('p','Changes save to this same private file only when you choose Save. Up to '+current.maxVersions+' previous versions are kept. Editing an uploaded or binary file requires Edit copy.',d);
    const area=el('textarea',null,d);
    area.setAttribute('aria-label','Draft content');
    area.value=current.text;
    const status=el('p','',d);status.setAttribute('role','status');
    const history=el('section',null,d,'ws-draft-history');
    const historyTitle=el('h3','Version history',history);
    const versions=el('div',null,history);
    const versionPreview=el('div',null,history);
    history.hidden=true;
    const notesPanel=el('section',null,d,'ws-draft-notes');
    el('h3','Private passage notes',notesPanel);
    el('p','Notes stay in your private Space. They attach only to the exact saved revision and wording; changed revisions show the original excerpt separately.',notesPanel);
    const noteForm=el('div',null,notesPanel,'ws-draft-note-form');noteForm.hidden=true;
    const noteList=el('div',null,notesPanel);notesPanel.hidden=true;
    const dirty=()=>area.value!==current.text;
    let busy=false;
    const run=fn=>async()=>{
        if(busy||!d.open)return;
        busy=true;area.readOnly=true;status.textContent="";
        try{await fn()}catch(error){status.textContent=error.message}finally{busy=false;area.readOnly=false}
    };
    const apply=result=>{
        current=result;area.value=result.text;
        renderVersions();versionPreview.replaceChildren();
    };
    async function refreshNotes(){
        const result=await api('draft-notes',fileKey(f));
        if(!d.open)return;
        noteList.replaceChildren();
        if(!result.notes.length)el('p','No private passage notes yet.',noteList);
        for(const note of result.notes){
            const item=el('article',null,noteList);
            el('strong',note.anchored?'Anchored to saved revision':'Historical excerpt — revision changed',item);
            el('blockquote',note.excerpt,item);el('p',note.note,item);
            if(note.anchored)btn(item,'Locate passage',()=>{
                if(dirty()){status.textContent='Save or discard edits before locating a saved passage.';return;}
                const chars=Array.from(area.value);
                if(chars.slice(note.start,note.end).join('')!==note.excerpt){
                    status.textContent='The passage no longer matches.';return;
                }
                const start=chars.slice(0,note.start).join('').length;
                const end=chars.slice(0,note.end).join('').length;
                area.focus();area.setSelectionRange(start,end);
            });
            btn(item,'Delete private note',run(async()=>{
                if(!confirm('Delete this private note?'))return;
                await api('draft-note-delete',{...fileKey(f),noteId:note.id,confirm:true});
                await refreshNotes();
            }));
        }
    }
    async function addPassageNote(){
        if(dirty()){status.textContent='Save the original before adding a passage note.';return;}
        const start=Array.from(area.value.slice(0,area.selectionStart)).length;
        const end=Array.from(area.value.slice(0,area.selectionEnd)).length;
        const excerpt=area.value.slice(area.selectionStart,area.selectionEnd);
        if(end<=start||end-start>2000){status.textContent='Select up to 2,000 characters of the saved draft first.';return;}
        const expectedToken=current.token;
        notesPanel.hidden=false;noteForm.hidden=false;noteForm.replaceChildren();
        el('blockquote',excerpt,noteForm);
        const body=el('textarea',null,noteForm);
        body.maxLength=2000;body.setAttribute('aria-label','Private note');body.placeholder='Write a private note about this passage';
        btn(noteForm,'Save private note',run(async()=>{
            if(dirty()){status.textContent='Discard or save draft changes before anchoring this note.';return;}
            await api('draft-note-create',{...fileKey(f),expectedToken,start,end,excerpt,note:body.value});
            noteForm.hidden=true;noteForm.replaceChildren();
            await refreshNotes();status.textContent='Private passage note saved.';
        }),'Save private note','ws-primary');
        btn(noteForm,'Cancel note',()=>{noteForm.hidden=true;noteForm.replaceChildren()});
        await refreshNotes();body.focus();
    }
    function renderVersions(){
        versions.replaceChildren();
        if(!current.versions.length)el('p','No previous versions yet.',versions);
        for(const item of current.versions)btn(versions,'Version '+item.version+' · '+new Date(item.savedAt).toLocaleString(),run(async()=>{
            const saved=await api('draft-version',{...fileKey(f),version:item.version});
            if(!d.open)return;
            versionPreview.replaceChildren();
            el('strong','Version '+saved.version,versionPreview);
            el('pre',saved.text,versionPreview);
            btn(versionPreview,'Restore version '+saved.version,run(async()=>{
                const extra=dirty()?' Your unsaved draft will be discarded.':'';
                if(!confirm('Restore version '+saved.version+' to the original file? Current saved text remains in history.'+extra))return;
                const updated=await api('draft-restore',{...fileKey(f),version:saved.version,expectedToken:current.token,confirm:true});
                if(!d.open)return;
                apply(updated);status.textContent='Previous version restored.';await changed();
                if(!notesPanel.hidden)await refreshNotes();
            }));
        }), 'Preview version '+item.version);
    }
    const bar=el('nav',null,d);
    btn(bar,'Save original',run(async()=>{
        const updated=await api('draft-save',{...fileKey(f),text:area.value,expectedToken:current.token});
        if(!d.open)return;
        apply(updated);status.textContent='Saved in the original file.';await changed();
        if(!notesPanel.hidden)await refreshNotes();
    }),'Save original','ws-primary');
    btn(bar,'Version history',()=>{history.hidden=!history.hidden;if(!history.hidden)renderVersions();});
    btn(bar,'Add private note',run(addPassageNote));
    btn(bar,'Private notes',run(async()=>{notesPanel.hidden=!notesPanel.hidden;if(!notesPanel.hidden)await refreshNotes();}));
    const exit=()=>{
        const unsavedNote=!noteForm.hidden && Boolean(noteForm.querySelector('textarea')?.value.trim());
        if(!busy && ((!dirty()&&!unsavedNote)||confirm('Discard unsaved draft or note changes?')))d.close();
    };
    d.querySelector('header button').onclick=exit;
    d.addEventListener('cancel',e=>{e.preventDefault();exit()});
    btn(bar,'Done',exit);
    area.focus();
}
// These links organize the owner's files. They never grant access to another file.
async function pageFamily(f,previewDialog){
    const links=await api('page-navigation',fileKey(f));
    if(!previewDialog.open)return;
    const d=modal('Page navigation');
    el('p','Children are separate private files. Trashing a page removes its navigation links, not its children. Restoring it does not reconnect them.',d);
    async function openRelated(id){
        const latest=await api('list');
        if(!d.open)return;
        const page=latest.files.find(item=>item.source==='generated' && item.id===id);
        if(!page){status.textContent='This page is no longer available.';return}
        d.close();previewDialog.close();await preview(page);
    }
    const path=el('nav',null,d);path.setAttribute('aria-label','Parent pages');
    for(const parent of links.ancestors)btn(path,parent.name,()=>openRelated(parent.id),'Open parent '+parent.name);
    const here=el('strong',f.name,path);here.setAttribute('aria-current','page');
    el('h3','Child pages',d);
    const children=el('div',null,d);
    if(!links.children.length)el('p','No child pages.',children);
    for(const child of links.children)btn(children,child.name,()=>openRelated(child.id),'Open child '+child.name);
    const status=el('p','',d);status.setAttribute('role','status');
    if(links.canCreate){
        btn(d,'New child page',()=>{
            const form=modal('New private child page');
            const name=el('input',null,form);name.setAttribute('aria-label','Child page name');name.placeholder='Page name';name.maxLength=155;
            const content=el('textarea',null,form);content.setAttribute('aria-label','Child page text');content.placeholder='Write the first paragraph';content.maxLength=100000;
            const msg=el('p','',form);msg.setAttribute('role','status');
            const create=btn(form,'Create child page',async()=>{
                if(!name.value.trim()){name.focus();return}
                if(!content.value.trim()){content.focus();return}
                create.disabled=true;
                try{
                    const n=name.value.trim();
                    const r=await api('page-create-child',{source:f.source,id:f.id,name:/[.](md|txt)$/i.test(n)?n:n+'.md',text:content.value});
                    await changed();
                    if(form.open){form.close();await openRelated(r.id)}
                }catch(error){if(form.open)msg.textContent=error.message}finally{create.disabled=false}
            });
            btn(form,'Cancel',()=>form.close());
            name.focus();
        });
    }else el('p','Another child cannot be added here.',d);
    btn(d,'Done',()=>d.close());
}
async function preview(f,optionsOnly=false){
    const d=modal(f.name);
    const bar=el('nav',null,d);
    const showFavorite=()=>{mark.textContent=f.favorite?'Remove favorite':'Add to favorites';
        mark.setAttribute('aria-label',mark.textContent);mark.setAttribute('aria-pressed',String(f.favorite));};
    const mark=btn(bar,'Checking favorite…',async()=>{
        mark.disabled=true;
        try{
            const current=await api('favorite',{...fileKey(f),favorite:!f.favorite});
            f.favorite=current.favorite;showFavorite();
            if(!space.hidden)await changed();
        }finally{mark.disabled=false;}
    });
    mark.disabled=true;
    // Preview may be reached from global search or projects; obtain current
    // owner-local state, not a guessed flag from different metadata sources.
    api('favorite-state',fileKey(f)).then(current=>{
        if(d.open){f.favorite=current.favorite;showFavorite();mark.disabled=false;}
    }).catch(()=>{if(d.open){mark.textContent='Favorite unavailable';mark.setAttribute('aria-label',mark.textContent);}});
    let file,url;
    const get=async()=>url ||= URL.createObjectURL(file ||= await asFile(f));
    d.addEventListener('close',()=>{if(url)URL.revokeObjectURL(url);if(!space.hidden)refresh().catch(()=>{});});
    if(optionsOnly)btn(bar,'Open preview',()=>{d.close();return preview(f)});
    let originalButton=null;
    const addOriginal=()=>{if(!originalButton)originalButton=btn(bar,'Edit original',()=>{d.close();return draftEditor(f)});};
    if(f.editable)addOriginal();
    btn(bar,'Download',async()=>{const a=el('a');a.href=await get();a.download=f.name;a.click()});
    btn(bar,'Rename',async()=>{
        const name=prompt('Rename file',f.name);
        if(name){await api('rename',{...fileKey(f),name});d.close();await changed()}
    });
    btn(bar,'Move',async()=>{
        await refresh();const picker=modal('Move to');
        for(const dest of ['',...state.folders])btn(picker,dest||'All files',async()=>{
            await api('move',{...fileKey(f),folder:dest});picker.close();d.close();await changed();
        });
    });
    btn(bar,'Move to Trash',async()=>{
        if(confirm('Move '+f.name+' to Trash? You can restore it for up to 30 days. Project and page links will be removed, but child files will stay.')){await api('delete',fileKey(f));d.close();await changed()}
    });
    el('small',Math.ceil(f.size/1024)+' KB · Created '+new Date(f.createdAt).toLocaleString()+' · Modified '+new Date(f.modified||f.createdAt).toLocaleString(),d);
    if(optionsOnly)return;
    const media={Images:'img',Videos:'video',Audio:'audio'}[kind(f)];
    if(media){
        const player=el(media,null,d);player.controls=true;player.src=await get();
    }else if(ext(f)==='pdf'){
        const pdf=el('iframe',null,d);pdf.title=f.name;pdf.src=await get();
    }else{
        const body=el('pre','Loading…',d);
        const res=await api('preview',fileKey(f));
        body.textContent=res.text;
        if(res.editable)addOriginal();
        if(res.privatePage)btn(bar,'Page navigation',()=>pageFamily(f,d));
        if(['xlsx','docx','pptx','md','txt','html','json','csv'].includes(ext(f)))
            btn(bar,'Edit copy',()=>{d.close();editor(ext(f),f.name,res.text)});
    }
}
window.previewSpaceFile=guard(preview);
let repo='Default',filename='main.js',snapshot='',approval=true;
const code=(action,data={})=>api(action,{mode:'code',repo,name:filename,...data});
coding.innerHTML='<header></header><section class="code-home"><svg viewBox="0 0 24 24" width="48" height="48" fill="none" stroke="currentColor"><path d="M6 19a5 5 0 0 1-1-9 7 7 0 0 1 14-1 5 5 0 0 1-1 10M7 10l3 3-3 3m5 0h5"/></svg><h2>What should we build?</h2></section><article hidden><nav></nav><textarea spellcheck="false" aria-label="Code editor"></textarea><footer></footer><pre role="status"></pre></article><aside><header></header><section><textarea rows="2" placeholder="Do anything" aria-label="Coding task"></textarea><nav></nav></section></aside>';
const home=coding.querySelector('.code-home'),panel=coding.querySelector('article'),codeArea=panel.querySelector('textarea'),out=panel.querySelector('pre'),controls=panel.querySelector('nav'),commands=panel.querySelector('footer');
const task=coding.querySelector('aside textarea'),toolbar=coding.querySelector('aside nav'),envBar=coding.querySelector('aside header');
const write=message=>{out.textContent=message;out.scrollTop=0};
function showEditor(visible){
    panel.hidden=!visible;
    home.hidden=visible;
}
const unsaved=()=>codeArea.value!==snapshot&&!confirm('Discard unsaved changes?');
async function loadFile(name){
    const data=await code('open',{name});
    filename=name;
    snapshot=codeArea.value=data.text;
    controls.replaceChildren();
    select(controls,[...new Set([name,...data.files])],'Select file',async file=>{
        if(unsaved()){controls.firstChild.value=filename;return}
        await loadFile(file);write('');
    });
    btn(controls,'＋ File',async()=>{
        const newName=prompt('Source file name','main.js');
        if(newName&&!unsaved())await loadFile(newName);
    });
    btn(controls,'Search',async()=>{
        const query=prompt('Search saved code');
        if(query)write((await code('search',{query})).output);
    });
    btn(controls,'Save & diff',saveCode,'Save & diff','ws-primary');
    btn(controls,'×',()=>showEditor(false),'Minimize workspace');
}
async function saveCode(){
    const data=await code('save',{text:codeArea.value});
    snapshot=codeArea.value;
    write(data.output||'Saved. No changes.');
}
async function environment(){
    const data=await code('open');
    const d=modal('Workspace repository');
    for(const r of data.repos.concat(['＋ New repository']))btn(d,r,async()=>{
        const value=r.startsWith('＋')?prompt('Repository name'):r;
        if(!value||unsaved())return;
        const res=await code('open',{repo:value});
        repo=value;d.close();
        env.textContent='☁  '+repo+' environment';
        await loadFile(res.files[0]||'main.js');
        showEditor(true);write('');
    });
}
const env=btn(envBar,'☁  Default environment',environment,'Environment selector');
btn(envBar,'Workspace',()=>showEditor(true));
btn(envBar,'History',async()=>{
    const d=modal('Coding tasks');
    const {history}=await code('open');
    if(!history.length)el('p','No coding tasks yet.',d);
    history.forEach(([prompt,answer])=>btn(d,prompt,()=>{d.close();showEditor(true);write(answer)}));
});
btn(toolbar,'＋',()=>{
    const picker=el('input');picker.type='file';
    picker.onchange=guard(async()=>{
        const file=picker.files[0];
        if(!file||unsaved())return;
        if(file.size>100000)throw new Error('Select a source file smaller than 100 KB.');
        await loadFile(file.name);
        codeArea.value=await file.text();showEditor(true);
    });picker.click();
},'Open source file');
const policy=btn(toolbar,'Ask for approval',()=>{
    approval=!approval;
    policy.textContent=approval?'Ask for approval':'Allow checks';
});
const modelButton=btn(toolbar,'Model',async()=>{
    const {modelStatus:status}=await request('/api/settings');
    const d=modal('Select model');
    el('small',status.message||status.model,d);
    for(const model of status.installedOllamaModels||[])btn(d,model,async()=>{
        await request('/api/settings',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({provider:'ollama',ollama_model:model})});
        modelButton.textContent=model;d.close();
    });
    if(!window.account)btn(d,'Model settings',()=>{d.close();openSettingsDialog()});
},'Coding model');
btn(toolbar,'🎙',()=>{
    const Recognition=window.SpeechRecognition||window.webkitSpeechRecognition;
    if(!Recognition)throw new Error('Voice input is unavailable in this browser.');
    const speech=new Recognition();
    speech.onresult=e=>task.value+=e.results[0][0].transcript;
    speech.onerror=e=>alert('Dictation: '+e.error);
    speech.start();
},'Dictate');
const send=btn(toolbar,'↑',async()=>{
    const prompt=task.value.trim();
    if(!prompt)return;
    showEditor(true);
    if(codeArea.value!==snapshot){
        if(!confirm('Save this file before asking?'))return;
        await saveCode();
    }
    send.disabled=true;write('Working…');
    const active=repo+'/'+filename;
    try{
        const result=await code('ask',{prompt});
        if(active!==repo+'/'+filename)return;
        write(result.output);
        task.value='';
        const source=result.output.match(/\x60{3}[^\n]*\n([\s\S]+?)\x60{3}/);
        if(source)btn(out,'Review in editor',()=>{if(!unsaved())codeArea.value=source[1]});
    }catch(e){write(e.message)}finally{send.disabled=false}
},'Send coding task','ws-primary');
task.onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();send.click()}};
function runTests(){
    const frame=el('iframe',null,document.body);
    frame.hidden=true;
    frame.sandbox='allow-scripts';
    const finish=message=>{
        clearTimeout(timer);frame.remove();window.removeEventListener('message',receive);write(message);
    };
    const timer=setTimeout(()=>finish('Execution timed out.'),5000);
    const receive=e=>{
        if(e.source===frame.contentWindow&&typeof e.data==='string')finish(e.data.slice(0,20000));
    };
    window.addEventListener('message',receive);
    frame.onload=()=>frame.contentWindow.postMessage(codeArea.value,'*');
    frame.src='/runner.html';
}
const command=select(commands,['Run JavaScript tests','Check Python syntax','git status','git diff','git commit','git log'],'Terminal command',()=>{});
btn(commands,'Run',async()=>{
    const cmd=command.value;
    if((approval||cmd==='git commit')&&!confirm('Run '+cmd+' in '+repo+'?'))return;
    write('$ '+cmd+'\nRunning…');
    if(cmd==='Run JavaScript tests'){runTests();return}
    if(cmd==='Check Python syntax'&&snapshot!==codeArea.value){write('Save your Python file first.');return}
    try{write('$ '+cmd+'\n'+(await code('command',{command:cmd})).output)}catch(e){write(e.message)}
});
btn(commands,'Download',()=>{
    const url=URL.createObjectURL(new Blob([codeArea.value],{type:'text/plain'}));
    const a=el('a');a.href=url;a.download=filename;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
});
btn(coding.querySelector('header'),'×',()=>closeSpaceView(),'Back to chat');
window.openCoding=guard(async()=>{
    show(coding);
    $('#sidebar-more-menu')?.setAttribute('hidden','');
    if(!controls.children.length)await loadFile(filename);
    const status=await request('/api/status');
    modelButton.textContent=status.model||'Model';
    task.focus();
});
$('#more-coding-btn')?.addEventListener('click',e=>{e.stopImmediatePropagation();window.openCoding()},{capture:true});
})();
