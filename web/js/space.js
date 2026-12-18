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
const categories=['Suggested','All','Spaces','Pages','Slides','Sheets','Images','Sites','Meetings','Videos'];
let state={files:[],folders:[]},category='Suggested',folder='',grid=false,order='Recent',q='';
const ext=f=>f.name.split('.').pop().toLowerCase();
function kind(f){
    if(/^(pptx)$/.test(ext(f)))return 'Slides';
    if(/^(csv|xlsx|tsv)$/.test(ext(f)))return 'Sheets';
    if(/^(html|htm)$/.test(ext(f)))return 'Sites';
    if(/^(jpg|jpeg|png|bmp|webp|gif)$/.test(ext(f)))return 'Images';
    if(/^(mp4|mov|avi|mkv|webm)$/.test(ext(f)))return 'Videos';
    if(/^(wav|mp3|ogg|aac|flac|m4a|wma)$/.test(ext(f)))return 'Meetings';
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
search.oninput=()=>{q=search.value;render()};
btn(header,'＋ Create',()=>createMenu(),'Create','ws-primary');
btn(header,'×',()=>closeSpaceView(),'Back to chat');
const tabs=el('div',null,nav,'ws-tabs');
for(const c of categories)btn(tabs,c,()=>{category=c;folder='';render()});
btn(nav,'≡',()=>{
    const d=modal('Sort files');
    for(const x of ['Recent','Name','Size','Oldest'])btn(d,x,()=>{order=x;d.close();render()});
},'Sort');
const gridBtn=btn(nav,'⊞',()=>{grid=true;render()},'Grid view');
const listBtn=btn(nav,'☷',()=>{grid=false;render()},'List view');
function render(){
    results.replaceChildren();
    Array.from(tabs.children).forEach(b=>b.classList.toggle('chosen',b.textContent===category));
    listBtn.classList.toggle('chosen',!grid);
    gridBtn.classList.toggle('chosen',grid);
    results.classList.toggle('grid',grid);
    const match=s=>s.toLowerCase().includes(q.toLowerCase());
    if(category==='Spaces'&&!folder){
        state.folders.filter(match).forEach(name=>btn(results,'▱  '+name,()=>{folder=name;render()}));
    }else{
        if(folder)btn(results,'‹ Spaces  /  '+folder,()=>{folder='';render()});
        const files=state.files.filter(f=>match(f.name)&&(folder?f.folder===folder:['Suggested','All',kind(f)].includes(category)));
        files.sort((a,b)=>order==='Name'?a.name.localeCompare(b.name):order==='Size'?b.size-a.size:(order==='Oldest'?1:-1)*(Date.parse(a.modified)-Date.parse(b.modified)));
        for(const f of files){
            const row=btn(results,'',()=>preview(f),f.name,'ws-row');
            el('b',ext(f).slice(0,5).toUpperCase(),row);
            const detail=el('span',f.name,row);
            el('small',[kind(f),f.folder,new Date(f.modified).toLocaleDateString()].filter(Boolean).join(' · '),detail);
            el('small','You  ·  '+Math.ceil(f.size/1024)+' KB',row);
            el('span','•••',row);
        }
    }
    if(!results.childElementCount){
        const empty=el('div',null,results,'ws-empty');
        el('span','▤',empty);
        el('p',q?'No results':'No '+(['Suggested','All'].includes(category)?'files':category.toLowerCase())+' yet',empty);
        if(!q)btn(empty,category==='Spaces'?'＋ Create space':'＋ Create',()=>category==='Spaces'?newFolder():createMenu());
    }
}
async function refresh(){
    state=await api('list');
    render();
}
async function changed(){
    await refresh();
    window.dispatchEvent(new Event('spacechange'));
}
window.openSpaceView=guard(async target=>{
    if(categories.includes(target)){
        category=target;
        folder=q=search.value='';
    }
    show(space);
    results.textContent='Loading…';
    await refresh();
});
async function newFolder(){
    const name=prompt('Name your space');
    if(!name?.trim())return;
    await api('folder',{folder:name.trim()});
    category='Spaces';folder='';await changed();
}
function createMenu(){
    const d=modal('Create');
    for(const [label,fmt] of Object.entries({'Space':'','Page':'docx','Slides':'pptx','Sheet':'xlsx','Site':'html','PDF':'pdf','Markdown':'md','Text':'txt','CSV':'csv','JSON':'json','Upload file':'upload'})){
        btn(d,label,()=>{d.close();return fmt==='upload'?upload():fmt?editor(fmt):newFolder()});
    }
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
    if(!state.files.length)el('p','No files yet.',d);
    state.files.forEach(f=>btn(d,f.name,async()=>{const selected=await asFile(f);d.close();return callback(selected)}));
});
async function preview(f){
    const d=modal(f.name);
    const bar=el('nav',null,d);
    let file,url;
    const get=async()=>url ||= URL.createObjectURL(file ||= await asFile(f));
    d.addEventListener('close',()=>{if(url)URL.revokeObjectURL(url)});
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
    btn(bar,'Delete',async()=>{
        if(confirm('Delete '+f.name+' permanently?')){await api('delete',fileKey(f));d.close();await changed()}
    });
    el('small',Math.ceil(f.size/1024)+' KB · Created '+new Date(f.createdAt).toLocaleString()+' · Modified '+new Date(f.modified||f.createdAt).toLocaleString(),d);
    const media={Images:'img',Videos:'video',Meetings:'audio'}[kind(f)];
    if(media){
        const player=el(media,null,d);player.controls=true;player.src=await get();
    }else if(ext(f)==='pdf'){
        const pdf=el('iframe',null,d);pdf.title=f.name;pdf.src=await get();
    }else{
        const body=el('pre','Loading…',d);
        const res=await api('preview',fileKey(f));
        body.textContent=res.text;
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
