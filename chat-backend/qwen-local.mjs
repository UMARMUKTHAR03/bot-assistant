// Optional no-Ollama CPU bridge. Install the pinned dependency in this directory
// and supply a verified local model file. Never listens on a public interface.
import http from 'node:http';
import {getLlama,LlamaChatSession,QwenChatWrapper} from 'node-llama-cpp';
const file=process.argv[2],name=process.argv[3]||'qwen3.5:4b',port=Number(process.argv[4]||8768);
const reasoningBudget=Math.max(0,Math.min(192,Number(process.argv[5])||0));
if(!file)throw Error('Expected a verified Qwen3 GGUF filepath');
const llama=await getLlama({gpu:false,build:'never',progressLogs:false});
const model=await llama.loadModel({modelPath:file,gpuLayers:0,useMmap:true});
let busy=false,waiting=0;
function write(r,status,body){if(r.destroyed||r.writableEnded)return;r.writeHead(status,{'Content-Type':'application/json','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'});r.end(JSON.stringify(body));}
const server=http.createServer(async(req,res)=>{
 if(!['localhost:'+port,'127.0.0.1:'+port].includes(req.headers.host)||req.headers.origin){return write(res,403,{error:'Loopback server-to-server API only'});}
 if(req.method==='GET'&&req.url==='/v1/models')return write(res,200,{data:[{id:name}]});
 if(req.method!=='POST'||req.url!=='/v1/chat/completions')return write(res,404,{error:'Not found'});
 if(busy){
   if(waiting>=1)return write(res,429,{error:'Local model busy'});
   waiting++;const until=Date.now()+3500;
   try{while(busy&&Date.now()<until&&!res.destroyed)await new Promise(ok=>setTimeout(ok,25));}
   finally{waiting--;}
   if(res.destroyed)return;
   if(busy)return write(res,429,{error:'Local model busy'});
 }
 let size=0,chunks=[];const abort=new AbortController();res.once('close',()=>{abort.abort();});
 let ctx,session,streaming=false,emitted=0;
 try{
  busy=true;
  for await (const chunk of req){size+=chunk.length;if(size>60000)return write(res,413,{error:'Too large'});chunks.push(chunk);}
  let data;try{data=JSON.parse(Buffer.concat(chunks).toString('utf8'));}catch{return write(res,400,{error:'Invalid JSON'});}
  const rows=data.messages;
  streaming=data.stream===true;
  if(data.model!==name||!Array.isArray(rows)||rows.length<1||rows.length>14||rows.at(-1).role!=='user'||rows.some(x=>!x||typeof x.content!=='string'||!['system','user','assistant'].includes(x.role)))return write(res,400,{error:'Invalid messages'});
  ctx=await model.createContext({contextSize:4096,threads:4,sequences:1,batchSize:192});
  session=new LlamaChatSession({contextSequence:ctx.getSequence(),chatWrapper:new QwenChatWrapper({variation:name.includes('3.5')?'3.5':'3',thoughts:reasoningBudget?'auto':'discourage'})});
  const history=rows.slice(0,-1).map(x=>x.role==='assistant'?{type:'model',response:[x.content]}:{type:x.role,text:x.content});if(history.length)session.setChatHistory(history);
  const push=(chunk)=>res.write("data: "+JSON.stringify({model:name,choices:[{index:0,delta:{content:chunk},finish_reason:null}]})+"\n\n");
  if(streaming){
    res.writeHead(200,{"Content-Type":"text/event-stream; charset=utf-8","Cache-Control":"no-store","X-Oxygen-Main-Response":"1","X-Accel-Buffering":"no"});
    res.flushHeaders();
  }
  const result=await session.promptWithMeta(rows.at(-1).content,{signal:abort.signal,maxTokens:Math.min(320,Math.max(1,data.max_tokens||160)),temperature:0.3,seed:43,budgets:{thoughtTokens:reasoningBudget},
    // onTextChunk is the pinned binding's main-answer callback, not reasoning or replay of a completed reply.
    onTextChunk:streaming?(piece)=>{
      if(!piece || abort.signal.aborted || res.destroyed)return;
      emitted+=Buffer.byteLength(piece);
      if(emitted>24000 || res.writableLength>65536){abort.abort();return;}
      push(piece);
    }:undefined});
  const text=result.response.filter(x=>typeof x==='string').join('').trim();
  if(!text || (streaming && !emitted))throw Error('No answer generated');
  // Release the previous context before answering: the next sequential HTTP request must not race cleanup.
  session.dispose();session=null;await ctx.dispose();ctx=null;
  if(streaming){ if(!res.destroyed&&!abort.signal.aborted)res.end('data: [DONE]\n\n');return; }
  write(res,200,{model:name,choices:[{message:{role:'assistant',content:text},finish_reason:result.stopReason}]});
 }catch{
  if(streaming&&res.headersSent){
    if(!res.destroyed && !res.writableEnded)res.end();
  }else return write(res,503,{error:'Local inference could not complete'});
 }
 finally{try{if(session)session.dispose();if(ctx)await ctx.dispose();}finally{busy=false;}}
});
server.listen(port,'127.0.0.1',()=>console.log('Local private model ready at 127.0.0.1:'+port+'; '+name));
