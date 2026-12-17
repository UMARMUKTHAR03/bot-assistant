// This page runs only in an opaque-origin sandbox. Tests execute in a disposable
// Worker inheriting the runner document's deny-by-default network policy.
addEventListener('message',event=>{
    if(event.source!==parent||parent===window||typeof event.data!=='string')return;
    const prefix = 'const lines=[]; console.log=(...args)=>{ if(lines.length<200)lines.push(args.join(" ").slice(0,200)) }; console.assert=(ok,msg)=>{ if(!ok)throw Error(msg||"Assertion failed") };\n';
    const suffix = '\n;postMessage(lines.join("\\n")+"\\nExecution complete.");';
    const url=URL.createObjectURL(new Blob([prefix,event.data,suffix],{type:'text/javascript'}));
    const worker=new Worker(url);
    function finish(message){
        worker.terminate();URL.revokeObjectURL(url);parent.postMessage(String(message).slice(0,20000),'*');
    }
    worker.onmessage=e=>finish(e.data);
    worker.onerror=e=>finish(e.message||'Test failed.');
    setTimeout(()=>finish('Execution exceeded 3 seconds.'),3000);
},{once:true});
