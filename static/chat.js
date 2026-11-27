import {$,$$,e,btn,empty,link,select,pill,get,post,op} from "./ui.js";

let scope="", desk, warn, reload, watch=null, active="", model="", available=[], state="unavailable";
const chosen=new Map();
const drawer=()=>$("#chat");
const prompt=()=>$("#prompt");
const selected=()=>chosen.get(scope)||new Set();

function renderSources() {
  const memory=[...selected()].filter(id=>id.startsWith("memory:")).map(id=>({id,data:{title:"Scoped memory "+id.slice(-8),body:true}}));
  const sources=(desk?.records||[]).filter(r=>["source","note","continuity","document","topic"].includes(r.kind)
     && r.data.body && r.data.freshness!=="removed");
  sources.push(...memory);
  $("#chat-sources").innerHTML=sources.length?sources.map(r=>'<label class="inline"><input type="checkbox" name="chat-ref" value="'+e(r.id)+'"'+
   (selected().has(r.id)?" checked":"")+'>'+e(r.data.title)+(r.data.freshness?" "+pill(r.data.freshness):"")+'</label>').join(""):empty("No text references available in this context.");
}

function renderMessages() {
  const rows=(desk?.records||[]).filter(r=>r.kind==="message").reverse();
  $("#messages").innerHTML=rows.map(r=>'<article><strong>'+e(r.data.role==="assistant"?"Nebula":"You")+'</strong><pre>'+
    e(r.data.body)+'</pre>'+(r.data.sources?.length?'<details><summary>References ('+r.data.sources.length+')</summary>'+
    r.data.sources.map(s=>'<p>'+link(s.url,s.title||s.id)+' <small>revision '+e(s.revision)+'</small></p>').join("")+'</details>':"")+'</article>').join("");
}
function update(nextScope,nextDesk,notice,refresh) {
  if(nextScope!==scope && !drawer().hidden) localStorage.setItem("bb.chat.draft."+scope,prompt().value);
  scope=nextScope;desk=nextDesk;warn=notice;reload=refresh;
  $("#chat-scope").textContent=desk.projects.find(p=>p.id===scope)?.data.title||"Shared desk";
  if(prompt().dataset.scope!==scope){
    prompt().dataset.scope=scope;prompt().value=localStorage.getItem("bb.chat.draft."+scope)||"";
  }
  renderSources();renderMessages();
}
async function models() {
  const info=(await get("connections")).ollama;
  state=info.state;available=info.models;
  if(!available.includes(model)) model=available.includes(localStorage.getItem("bb.chat.model"))?localStorage.getItem("bb.chat.model"):
    available.includes("qwen2.5:3b")?"qwen2.5:3b":"";
  $("#chat-model").innerHTML='<option value="">Select model</option>'+available.map(name=>'<option value="'+e(name)+'">'+e(name)+'</option>').join("");
  $("#chat-model").value=model;
  if(!active)$("#chat-progress").textContent=state==="ready"?"":"Ollama is "+state.replaceAll("_"," ")+". Local notes and records remain available.";
}
async function show() {
  drawer().hidden=false;$("#open-chat").setAttribute("aria-expanded","true");prompt().focus();await models();
}
function close() {
  drawer().hidden=true;$("#open-chat").setAttribute("aria-expanded","false");$("#open-chat").focus();
}
function attach(id){
  const ids=selected();
  if(ids.size>=8 && !ids.has(id))throw Error("Choose up to eight context references.");
  ids.add(id);chosen.set(scope,ids);renderSources();drawer().querySelector("details").open=true;
  show().catch(error=>warn(error.message));
}
async function poll(id,originScope) {
  try {
    const result=await get("chat",{id});
    if(["starting","streaming","saving"].includes(result.state)){
      $("#chat-progress").textContent=(result.thinking&&!result.partial?"Ollama is processing…":"Generating locally…")+
        (originScope!==scope?" in another context":"");
      const output=$("#live-output")||document.createElement("pre");
      output.id="live-output";output.textContent=originScope===scope?result.partial:"";
      if(!output.isConnected)$("#messages").append(output);
      watch=setTimeout(()=>poll(id,originScope),350);return;
    }
    active="";$("#cancel-chat").disabled=true;$("#live-output")?.remove();
    $("#chat-progress").textContent=result.state==="complete"?"Conversation saved locally.":(result.error||result.state.replaceAll("_"," "));
    if(result.state==="complete"){
      if(originScope===scope && prompt().value===localStorage.getItem("bb.chat.sent."+originScope)) prompt().value="";
      if(localStorage.getItem("bb.chat.draft."+originScope)===localStorage.getItem("bb.chat.sent."+originScope)) {
        localStorage.removeItem("bb.chat.draft."+originScope);
      }
      await reload();
    }
  } catch(error){active="";$("#cancel-chat").disabled=true;$("#chat-progress").textContent=error.message;}
}
function install(notice) {
  warn=notice;
  const safe=fn=>async event=>{try{await fn(event)}catch(error){warn(error.message)}};
  $("#open-chat").addEventListener("click",safe(show));
  $("#close-chat").addEventListener("click",close);
  $("#expand-chat").addEventListener("click",()=>{
    const expanded=drawer().classList.toggle("expanded");
    $("#expand-chat").setAttribute("aria-pressed",expanded);
    $("#expand-chat").textContent=expanded?"Collapse":"Expand";
  });
  $("#chat-model-refresh").addEventListener("click",safe(models));
  $("#chat-model").addEventListener("change",event=>{model=event.target.value;localStorage.setItem("bb.chat.model",model)});
  prompt().addEventListener("input",()=>localStorage.setItem("bb.chat.draft."+scope,prompt().value));
  $("#chat-sources").addEventListener("change",event=>{
    if(event.target.name!=="chat-ref")return;
    const ids=selected(),id=event.target.value;
    if(event.target.checked&&ids.size>=8){event.target.checked=false;warn("Choose up to eight references.");return;}
    if(event.target.checked)ids.add(id);else ids.delete(id);
    chosen.set(scope,ids);
  });
  $("#chat-form").addEventListener("submit",safe(async event=>{
    event.preventDefault();
    if(active)throw Error("Finish or cancel the active generation first.");
    if(!model)throw Error("Choose a local Ollama model.");
    const originScope=scope;
    localStorage.setItem("bb.chat.sent."+scope,prompt().value);
    const request={op:op(),scope,model,prompt:prompt().value,ids:[...selected()]};
    const generation=await post("chat",request);
    active=generation.id;$("#cancel-chat").disabled=false;
    $("#chat-progress").textContent="Starting the model…";
    clearTimeout(watch);await poll(active,originScope);
  }));
  $("#cancel-chat").addEventListener("click",safe(async()=>{if(active){await post("chat-cancel",{id:active});$("#chat-progress").textContent="Cancelling…";}}));
  drawer().addEventListener("keydown",event=>{if(event.key==="Escape")close()});
}
export const chat={install,update,attach};
