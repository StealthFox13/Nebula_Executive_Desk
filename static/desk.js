import {$,$$,e,btn,empty,pill,link,select,field,check,title,panel,date,duration,money,formValues,get,post,download} from "./ui.js";
import * as pages from "./pages.js";
import { chat } from "./chat.js";

let page="home", scope=localStorage.getItem("bb.scope")||"", state={}, guides=null, currentInfo=null;
let searchText="", allSearch=false, preview=null, clockFetched=0, editorAction=null, noticeTimer;
const view=$("#view"), dialog=$("#editor");
const pagesMap={home:"DESK",tasks:"TASKS",docs:"DOCUMENTS",inbox:"INBOX",receipts:"RECEIPTS",
  time:"TIME & VALUE",projects:"PROJECTS",world:"WORLDS",knowledge:"KNOWLEDGE",vault:"CONTEXT VAULT",
  protocol:"PROTOCOL",systems:"SYSTEMS",connections:"CONNECTIONS",search:"SEARCH",creative:"WORLD WORKSPACE"};

function notice(message) {
  const node=$("#notice");
  node.textContent=message;node.hidden=false;
  clearTimeout(noticeTimer);noticeTimer=setTimeout(()=>node.hidden=true,6500);
}
const safe = fn => async (...args) => {
  try{await fn(...args)}catch(error){notice(error.message)}
};
function record(id) {
  return state.records.find(r=>r.id===id)||state.projects.find(r=>r.id===id)|| (state.protocol?.id===id ? state.protocol : null);
}
function openDialog(heading,body,submit=null,button="Save") {
  editorAction=submit;
  $("#editor-content").innerHTML='<form id="editor-form"><h2 id="dialog-title">'+e(heading)+'</h2>'+body+
    '<div class="actions">'+(submit?'<button class="primary">'+e(button)+'</button>':"")+
    '<button type="button" data-action="close-dialog">'+(submit?"Cancel":"Close")+'</button></div></form>';
  if(!dialog.open) dialog.showModal();
}
function edit(kind,item=null,seed={}) {
  const current=item?.data||seed;
  const world=kind==="world";
  if(world) kind="project";
  let fields=field("title","Title",current.title);
  if(kind==="project"){
    fields+=field("area","Area",current.area)+field("order","Sort order",current.order??0,"number")+
      '<label>Classification'+select("type",["Project","World"],current.type||(world?"World":"Project"))+'</label>'+
      check("archived","Archived",current.archived);
  }else if(kind==="protocol"){
    fields=field("url","Reference URL",current.url)+field("version","Observed source version",current.version);
  }else if(kind==="draft"){
    fields='<label>Action'+select("action",pages.commands,current.action||"CREATE")+'</label>'+fields+
      field("list","Source list (name or ID)",current.list)+field("task_id","Target task or list ID",current.task_id)+
      field("due","Due date",current.due,"date")+field("parent","Parent Task ID",current.parent)+
      field("destination","Destination list / new name",current.destination)+field("previous","Previous Task ID",current.previous)+
      field("confirmation","Confirmation token (retained with draft)",current.confirmation)+field("body","Original notes",current.body,"textarea");
  }else{
    fields+=field("body",kind==="handoff"?"Handoff brief":"Details",current.body,"textarea");
    if(kind==="document"||kind==="topic") fields+=field("url","Source HTTPS URL",current.url,"url");
    if(kind==="note"||kind==="continuity"||kind==="qrg"||kind==="topic") fields+=field("source","Source / reference",current.source);
    if(kind==="planning") fields+='<label>Priority'+select("priority",pages.priorities,current.priority)+'</label>'+
      '<label>Execution lane'+select("lane",pages.lanes,current.lane||"Ready")+'</label>'+
      (current.task_id?"":field("due","Known due date",current.due,"date"))+field("estimate","Work estimate",current.estimate);
    if(kind==="topic") fields+=field("question","Open questions",current.question,"textarea")+field("next_session","Next session",current.next_session)+
      field("notebook","Notebook or source collection",current.notebook)+field("book","Physical book / volume",current.book)+
      field("page","Handwritten page(s)",current.page)+'<label>Paper progress'+
      select("paper_status",[["not_started","Not started"],["planned","Planned"],["in_progress","In progress"],["written","Written"],["indexed","Indexed"],
      ...(current.paper_status&&!["not_started","planned","in_progress","written","indexed"].includes(current.paper_status)?[[current.paper_status,current.paper_status]]:[])],
      current.paper_status||"not_started")+'</label><label>Related note'+select("notes_ref",[["","None"],...state.records.filter(r=>r.kind==="note").map(r=>[r.id,r.data.title])],current.notes_ref)+'</label>';
  }
  openDialog(item?"Edit "+kind:"New "+(world?"world":kind),'<div class="fields">'+fields+'</div>'+
    (item?.revision?'<div class="actions">'+btn("Revision history","revisions",item.id)+'</div>':""), async form=>{
    const values=formValues(form);
    if(kind==="project"){values.order=Number(values.order);values.archived=!!values.archived;}
    if(kind==="protocol") values.title=current.title;
    const data={...current,...values};
    await post("edit",{id:item?.id,revision:item?.revision||0,kind,scope:item?.scope??scope,data});
    dialog.close();notice("Saved locally");await refresh();
  });
}
async function refresh() {
  state=await get("state",{scope});
  clockFetched=Date.now();
  const options=pages.projectOptions(state.projects,true);
  const scopeControl=$("#scope");
  scopeControl.innerHTML=options.map(([key,label])=>'<option value="'+e(key)+'"'+(scope===key?" selected":"")+'>'+e(label)+'</option>').join("");
  $("#location").textContent=pagesMap[page];
  $$("[data-nav]").forEach(b=>{if(b.dataset.nav===page)b.setAttribute("aria-current","page");else b.removeAttribute("aria-current")});
  if(["connections","systems"].includes(page)) currentInfo=await get("connections");
  if(page==="knowledge"&&!guides) guides=await (await fetch("/guides.json")).json();
  const renders={
    home:()=>pages.deskPage(state,scope),time:()=>pages.timePage(state),tasks:()=>pages.tasksPage(state),
    docs:()=>pages.docsPage(state),inbox:()=>pages.inboxPage(state),projects:()=>pages.projectsPage(state),
    world:()=>pages.projectsPage(state,true,scope),knowledge:()=>pages.knowledgePage(state,guides),
    vault:()=>pages.vaultPage(state),protocol:()=>pages.protocolPage(state),systems:()=>pages.systemsPage(currentInfo),
    connections:()=>pages.connectionsPage(currentInfo),search:()=>pages.searchPage([]),
    creative:()=>creativePanel(),receipts:()=>pages.receiptsPage([])
  };
  view.innerHTML=renders[page]();
  if(page==="receipts") $("#receipt-list").innerHTML=pages.receiptRows((await get("receipts")).receipts);
  if(page==="vault") await loadMemory();
  if(page==="search") await runSearch();
  if(page==="creative") await loadStory();
  if(page==="inbox"&&preview) renderPreview();
  const minute=$("#clock-form input[name=minutes]");if(minute){minute.step="any";minute.min="0";}
  const notes=$("#clock-form textarea");
  if(notes&&localStorage.getItem("bb.clock."+state.clock.id)!==null) {
    notes.value=localStorage.getItem("bb.clock."+state.clock.id);
    $("#clock-notes").open=true;
  }
  chat.update(scope,state,notice,refresh);
}
async function navigate(next,focus=true) {
  page=next;$("#rail").classList.remove("open");$("#nav-toggle").setAttribute("aria-expanded","false");
  await refresh();if(focus)$("#main").focus();
}
async function chooseScope(id,newPage) {
  scope=id;localStorage.setItem("bb.scope",id);preview=null;
  await navigate(newPage||page,false);
}
async function runSearch() {
  const result=await get("search",{scope,q:searchText,all:allSearch?"1":"0"});
  view.innerHTML=pages.searchPage(result.records);
  $('input[name=all-contexts]').checked=allSearch;
  window.bbSearch=result.records;
}
function renderPreview() {
  $("#import-preview").innerHTML='<h3>Reconciliation preview</h3><p>Review the target revision and original source before applying.</p>'+
    '<form id="apply-form"><div class="stack">'+preview.rows.map((r,index)=>'<article class="list-row"><div class="split"><h3>'+e(r.data.title)+'</h3>'+
    pill(r.decision)+'</div>'+e(r.warning||"")+
    (["create","update"].includes(r.decision)?'<label class="inline"><input type="checkbox" name="row" value="'+index+'"> Select revision '+r.revision+'</label>':"")+
    '<details><summary>Compare current and proposed data</summary><pre>'+e(JSON.stringify({current:r.before,proposed:r.data},null,2))+'</pre></details></article>').join("")+
    '</div><div class="actions">'+btn("Select all new records","select-new")+'<button class="primary">Apply selected rows</button></div></form>';
}
function shapeHtml(heading,sections,foot="") {
  return '<!doctype html><html lang="en"><meta charset="utf-8"><title>'+e(heading)+'</title><style>body{max-width:740px;margin:48px auto;padding:0 24px;background:white;color:#172132;font:16px/1.6 Georgia,serif}h1{font-size:34px}h2{font-size:20px;margin-top:24px;border-bottom:1px solid #bbc4d0}p{white-space:pre-wrap;overflow-wrap:anywhere}.writing{height:160px;background:repeating-linear-gradient(#fff 0 25px,#c2c8cf 26px);print-color-adjust:exact}@media print{body{margin:0}}</style>'+
  '<h1>'+e(heading)+'</h1>'+sections.map(([header,body])=>'<h2>'+e(header)+'</h2><p>'+e(body)+'</p>').join("")+foot+'</html>';
}
function printTopic(item) {
  const d=item.data, notes=state.records.filter(r=>r.id===d.notes_ref||r.data.topic_id===item.id);
  download("Compendium-topic.html",shapeHtml(d.title,[["Book / pages",[(d.book||"Unassigned"),d.page,d.paper_status].filter(Boolean).join(" · ")],
    ["Learning goal",d.body],["Open questions",d.question],["Next session",d.next_session],["Sources",[d.source,d.url,d.notebook].filter(Boolean).join("\n")],
    ["Related notes",notes.map(r=>r.data.title+"\n"+r.data.body).join("\n\n")]],'<div class="writing"></div>'),"text/html");
}
function guideById(id){return guides.guides.find(g=>g.id===id);}
function printGuide(g){
  const refs=g.sources.map(id=>guides.sources.find(s=>s.id===id)).filter(Boolean);
  download("Compendium-session.html",shapeHtml(g.title,[["Notebook and pages","Book: __________________  Pages: ________  Date: ________"],
    ["Starting question",g.question],["Suggested session",g.steps.map((step,i)=>(i+1)+". "+step).join("\n")],
    ["Page layout",g.layout],["Sources",refs.map(r=>r.title+"\n"+(r.url||r.path||"")).join("\n\n")]],'<div class="writing"></div>'),"text/html");
}
async function loadMemory() {
  const rows=(await post("memory",{scope,verb:"list"})).records;
  $("#memory-list").innerHTML=rows.length?rows.map(r=>'<article class="list-row"><h3>'+e(r.title)+'</h3><p>'+e(r.text)+'</p>'+
    pill(r.state)+'<div class="actions">'+btn("Edit","memory-edit",r.id)+btn("Revisions","memory-revisions",r.id)+btn("Use in chat","attach","memory:"+r.id)+'</div></article>').join(""):empty("No memory records in this context.");
  window.bbMemory=rows;
}
function memoryEditor(row){
  openDialog(row?"Edit memory":"New memory",field("title","Title",row?.title)+field("text","Memory text",row?.text,"textarea")+
    '<div class="fields"><label>Kind'+select("kind",["project","decision","task","procedure","principle","observation","question"],row?.kind||"observation")+
    '</label><label>Evidence state'+select("state",["reported","confirmed","uncertain","closed","withdrawn"],row?.state||"reported")+'</label></div>'+
    '<label>Source snapshot'+select("source_id",[["","Owner entry"],...state.records.filter(r=>r.kind==="source"&&r.data.body&&r.data.freshness!=="removed").map(r=>[r.id,r.data.title])],row?.witness?.id||"")+'</label>'+
    field("links","Related memory IDs, comma-separated",(row?.links||[]).join(", ")),
    async form=>{const data=formValues(form);data.links=data.links.split(",").map(s=>s.trim()).filter(Boolean);
      await post("memory",{scope,verb:"save",record:{...data,id:row?.id,expected:row?.revision||0}});
      dialog.close();await loadMemory();notice("Memory revision saved.");});
}
function creativePanel(){
  const project=state.projects.find(p=>p.id===scope);
  return title(project?.data.title||"World workspace","Author-owned creative records.",
    btn("New story record","story-edit","","primary"))+
    panel("Storyship",'<div id="story-list"></div>')+
    panel("Advanced modules",'<form id="creative-form">'+
      '<div class="fields"><label>Module'+select("module",["story","studio","dream","librarian"],"studio")+'</label>'+
      field("verb","Command","board")+'</div>'+field("arguments","JSON arguments","{}","textarea")+
      '<button>Run selected command</button></form><details><summary>Module commands</summary><p>Story: list, history, lookout, packet. Studio: board, preview, plan, return. Dream: start, list, inspect, propose, review, return. Librarian: stage, search, review. Each module operates in the current world.</p></details><pre id="creative-output"></pre>');
}
async function loadStory(){
  const r=await post("story",{scope,verb:"list"});
  window.bbStory=r.records;
  $("#story-list").innerHTML=r.records.length?r.records.map(item=>'<article class="list-row"><h3>'+e(item.title)+'</h3><p>'+e(item.text)+'</p>'+
    pill(item.kind+" · "+item.state)+'<div class="actions">'+btn("Edit","story-edit",item.id)+(item.kind==="scene"?btn("Scene packet","scene-packet",item.id):"")+'</div></article>').join(""):empty("No story records in this world.");
}
function storyEditor(row){
  openDialog(row?"Edit story record":"New story record",field("title","Title",row?.title)+field("text","Text",row?.text,"textarea")+
    '<label>Record kind'+select("kind",["character","place","event","scene","relationship","asset","motif","rule","edition"],row?.kind||"scene")+
    '</label><label>State'+select("state",["proposed","canon","rumor","contradiction","unknown","withdrawn"],row?.state||"proposed")+'</label>'+
    field("source","Source / provenance",row?.source||"owner draft")+field("locator","Asset locator (for asset records)",row?.asset?.locator)+
    check("approve","I explicitly approve this revision as canon"),async form=>{
      const data=formValues(form),approved=Boolean(data.approve);
      const story={...row,...data,author_approve:approved,expected:row?.revision||0,links:(row?.links||[]).map(r=>r.id),
                   asset:data.kind==="asset"?{...row?.asset,locator:data.locator,media:row?.asset?.media||"image"}:null};
      await post("story",{scope,verb:"save",author_approve:approved,arguments:{record:story}});
      dialog.close();await loadStory();notice("Story revision saved.");});
}
function updateClock() {
  const clock=state.clock;
  if(!clock||!$("#clock-net")) return;
  const delta=Math.max(0,Date.now()-clockFetched);
  const net=clock.net_ms+(clock.state==="Working"?delta:0);
  $("#clock-net").textContent=duration(net);
  $("#clock-gross").textContent=duration(clock.gross_ms+delta);
  $("#clock-breaks").textContent=duration(clock.break_ms+(clock.state==="On break"?delta:0));
  $("#clock-value").textContent=money(net*45/3600000);
}
setInterval(updateClock,1000);
async function clockOperation(verb,notes,minutes,session=state.clock) {
  await post("clock",{verb,id:session?.id,revision:session?.revision,notes,minutes});
  if(session) localStorage.removeItem("bb.clock."+session.id);
  await refresh();notice("Office clock updated.");
}
const actions={
  page:navigate, scope:chooseScope, new:kind=>edit(kind), edit:id=>{const r=record(id)||window.bbSearch?.find(r=>r.id===id);if(r)edit(r.kind,r);},
  "close-dialog":()=>dialog.close(),
  inspect:id=>{const r=record(id)||window.bbSearch?.find(r=>r.id===id);openDialog(r?.data.title||"Record",'<pre>'+e(JSON.stringify(r?.data||{},null,2))+'</pre>'+
    (r?.revision?btn("Revision history","revisions",id):""));},
  revisions:async id=>{const r=await get("revisions",{id});openDialog("Revision history",pages.revisions(r.revisions));},
  "clock-history":async id=>{const r=await get("clock-history",{id});openDialog("Office clock history",pages.revisions(r.revisions));},
  "clock-edit":id=>{const s=state.clock_history.find(row=>row.id===id);openDialog("Correct office session",
    field("notes","Notes",s.notes,"textarea")+field("minutes","Extra minutes beyond recorded breaks",s.manual_seconds/60,"number"),
    async form=>{const x=formValues(form);await clockOperation("edit",x.notes,x.minutes,s);dialog.close();});dialog.querySelector('input[type="number"]').step="any";},
  clock:async verb=>clockOperation(verb,$('#clock-form textarea')?.value,$('#clock-form input[name=minutes]')?.value),
  "plan-override":async rid=>{const task=state.tasks.find(r=>r.id===rid);const {id}=await get("task-plan-id",{task:rid});
    edit("planning",record(id)||{id,revision:0,scope:task.scope,data:{title:task.data.title,task_id:rid,priority:task.effective_priority,lane:task.effective_lane}});},
  "manual-import":()=>openDialog("Import to Context Vault",'<label>Text or Markdown file<input type="file" name="file" accept=".txt,.md" required></label>',
    async form=>{const f=formValues(form).file;if(f.size>131072)throw Error("Choose a file under 128 KiB.");
      const bytes=new Uint8Array(await f.arrayBuffer());let raw="";
      for(let i=0;i<bytes.length;i+=8192)raw+=String.fromCharCode(...bytes.subarray(i,i+8192));
      const r=await post("source",{scope,name:f.name,encoded:btoa(raw)});dialog.close();await refresh();
      notice(r.status==="duplicate_snapshot"?"This source revision is already in the Vault.":"Source snapshot imported.");},"Import file"),
  attach:id=>chat.attach(id),
  "memory-new":()=>memoryEditor(),
  "memory-edit":id=>memoryEditor(window.bbMemory.find(r=>r.id===id)),
  "memory-revisions":async id=>openDialog("Memory history",pages.revisions((await post("memory",{scope,id,verb:"history"})).records)),
  "select-new":()=>preview.rows.forEach((r,i)=>{const c=$('input[name=row][value="'+i+'"]');if(c && r.decision==="create")c.checked=true}),
  review:id=>{const r=record(id);openDialog("Review "+r.data.title,'<pre>'+e(JSON.stringify(r.data,null,2))+'</pre><p>Confirm these exact values for export.</p>',
    async()=>{await post("review",{id,revision:r.revision});dialog.close();await refresh();notice("Reviewed for export.");},"Approve for export");},
  export:async format=>{
    const kind=format==="md"?"handoff":"draft";
    const ids=$$('input[name=export-'+kind+']:checked').map(n=>n.value);
    const result=await post("export",{kind,format,ids});
    download((kind==="draft"?"Task-Bridge-v1.3-A-M.":"Bladed-Bolt-handoffs.")+format,result.content);
    notice("Export created. Provider status is unchanged.");},
  "print-topic":id=>printTopic(record(id)),
  "print-guide":id=>printGuide(guideById(id)),
  "print-index":()=>download("Compendium-index.html",shapeHtml("Physical compendium index",state.records.filter(r=>r.kind==="topic"&&!r.data.archived)
    .map(r=>[r.data.title,[r.data.book||"Unassigned",r.data.page,r.data.paper_status||"not_started",r.data.source].filter(Boolean).join(" · ")])),"text/html"),
  "guide-topic":id=>{const g=guideById(id);const refs=g.sources.map(id=>guides.sources.find(s=>s.id===id)).filter(Boolean);
     edit("topic",null,{title:g.title,body:g.steps.join("\n"),question:g.question,guide_id:g.id,
       source:refs.map(r=>r.url||r.path||r.title).join("\n"),paper_status:"not_started"});},
  "drive-auth":async label=>{const out=await post("drive-auth",{label});
     openDialog("Authorize Google Drive",'<p>Google will ask for read-only Drive access. Your local folder mappings control what this app caches.</p>'+
       link(out.url,"Continue to Google consent")+'<p>Return here and refresh readiness after consent.</p>');},
  "drive-refresh":async()=>{await post("drive-refresh");notice("Drive refresh requested.");setTimeout(safe(refresh),900);},
  "drive-disconnect":label=>openDialog("Disconnect "+label,"<p>This revokes the local app credential. Existing snapshots stay on this computer.</p>",
    async()=>{const r=await post("drive-disconnect",{label});dialog.close();await refresh();notice(r.notice||"Drive disconnected.");},"Disconnect"),
  navigator:async()=>{await post("navigator");notice("Navigator launch requested.");},
  policy:()=>openDialog("Admit working policy",field("source","Policy source and version","","textarea")+field("policy","Working policy","","textarea")+
    check("approved","I approve this text as the active working policy")+check("replace","Replace an existing owner-admitted policy"),
    async form=>{const v=formValues(form);await post("admit",{...v,approved:!!v.approved,replace:!!v.replace});dialog.close();await refresh();notice("Working policy admitted.");},"Admit policy"),
  creative:id=>chooseScope(id,"creative"),
  "story-edit":id=>storyEditor(window.bbStory?.find(r=>r.id===id)),
  "scene-packet":id=>openDialog("Scene packet",'<label>Medium'+select("medium",["novel","comic","film","audio_drama","game","illustration","print","digital"])+'</label>',
    async form=>{const r=await post("story",{scope,verb:"packet",arguments:{id,medium:formValues(form).medium}});
      download("Storyship-scene-packet.json",JSON.stringify(r,null,2),"application/json");dialog.close();},"Export packet")
};
document.addEventListener("click",safe(async event=>{
  const t=event.target.closest("button");
  if(!t)return;
  if(t.dataset.nav){await navigate(t.dataset.nav);return;}
  if(t.dataset.action && actions[t.dataset.action]) await actions[t.dataset.action](t.dataset.id);
}));
document.addEventListener("submit",safe(async event=>{
  const f=event.target;
  event.preventDefault();
  if(f.id==="editor-form"&&editorAction) await editorAction(f);
  if(f.id==="search-form"){searchText=$("#global-search").value;await navigate("search");}
  if(f.id==="clock-form"){const x=formValues(f);await clockOperation("edit",x.notes,x.minutes);}
  if(f.id==="receipt-filter") $("#receipt-list").innerHTML=pages.receiptRows((await get("receipts",{q:formValues(f).q})).receipts);
  if(f.id==="import-form"){
    const {file,...args}=formValues(f);
    if(file.size>12500000)throw Error("Choose an export smaller than 12.5 MB.");
    preview=await post("preview",{...args,scope,raw:await file.text()});renderPreview();
  }
  if(f.id==="apply-form"){
    const selected=new FormData(f).getAll("row").map(Number);
    const result=await post("apply",{preview_id:preview.preview_id,selected});
    preview=null;await refresh();openDialog("Import outcomes",'<pre>'+e(JSON.stringify(result.outcomes,null,2))+'</pre>');
  }
  if(f.id==="guide-filter"){
    const {query,family,minutes}=formValues(f);
    $("#guide-list").innerHTML=pages.guideRows(guides.guides.filter(g=>
      (!family||g.family===family)&&(!minutes||g.minutes<=Number(minutes))&&[g.title,g.question,g.domain,...g.steps].join(" ").toLowerCase().includes(query.toLowerCase())));
  }
  if(f.id==="creative-form"){
    const v=formValues(f);const data=await post(v.module,{scope,verb:v.verb,arguments:JSON.parse(v.arguments)});
    $("#creative-output").textContent=JSON.stringify(data,null,2);
  }
}));
document.addEventListener("input",event=>{
  if(event.target.matches('#clock-form textarea')&&state.clock) localStorage.setItem("bb.clock."+state.clock.id,event.target.value);
});
document.addEventListener("change",safe(async event=>{
  if(event.target.id==="scope") await chooseScope(event.target.value);
  if(event.target.name==="all-contexts"){allSearch=event.target.checked;await runSearch();}
}));
$("#nav-toggle").addEventListener("click",()=>{
  const open=$("#rail").classList.toggle("open");$("#nav-toggle").setAttribute("aria-expanded",open);
});
chat.install(notice);
safe(refresh)();
