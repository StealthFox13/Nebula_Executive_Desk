import {$,e,btn,empty,pill,link,select,field,check,title,panel,date,clockDate,duration,money} from "./ui.js";
import {PRIORITIES} from "./priority.mjs";

const label={note:"Note",continuity:"Continuity",document:"Document",source:"Source snapshot",
  topic:"Compendium topic",qrg:"QRG idea",planning:"Local planning",task:"Google Tasks snapshot",
  draft:"Task command",handoff:"Handoff",archive:"Archived import",message:"Conversation"};
export const projectOptions = (projects,archived=false) => [["","Shared desk"],...projects
  .filter(p=>archived || !p.data.archived).sort((a,b)=>(a.data.order||0)-(b.data.order||0)||a.data.title.localeCompare(b.data.title))
  .map(p=>[p.id,p.data.title+(p.data.archived?" (archived)":"")])];
const simple = r => '<article class="list-row"><h3>'+e(r.data.title)+'</h3><small>'+e(label[r.kind]||r.kind)+'</small>'+
  (r.data.body?'<p>'+e(r.data.body.slice(0,320))+'</p>':"")+
  (r.data.url?'<p>'+link(r.data.url,"Source")+'</p>':"")+'</article>';
const list = (items,render=simple) => items.length?'<div class="stack">'+items.map(render).join("")+'</div>':empty("Nothing here yet.");
const group = (a,b) => '<div class="grid">'+a+b+'</div>';
const record = (r, extras="") => '<article class="list-row"><div class="split"><h3>'+e(r.data.title)+'</h3>'+
  pill(label[r.kind]||r.kind)+'</div>'+(r.data.body?'<p>'+e(r.data.body.slice(0,500))+'</p>':"")+
  (r.data.url?'<p>'+link(r.data.url,"Source")+'</p>':"")+
  (r.data.source?'<p class="meta">'+link(r.data.source)+'</p>':"")+
  (r.data.link_warning||r.data.migration_warning?'<p>'+e(r.data.link_warning||r.data.migration_warning)+'</p>':"")+
  '<div class="actions">'+btn("Open",["note","continuity","document","topic","qrg","draft","handoff","planning"].includes(r.kind)?"edit":"inspect",r.id)+extras+'</div></article>';
const receipt = r => '<article class="list-row"><div class="split"><h3>'+e(r.action.replaceAll("_"," "))+'</h3>'+pill(r.local_status)+'</div>'+
  '<small>'+e(date(r.at))+' · '+e(r.provider_status.replaceAll("_"," "))+'</small></article>';

export const priorities = [["","Unranked"],...PRIORITIES.map(p=>[p.code,p.code+" "+p.label])];
export const lanes = ["Ready","Waiting","Blocked"];
export const commands = ["CREATE_LIST","CREATE","CREATE_SUBTASK","MOVE_SUBTASK","UNNEST_TASK","UPDATE","COMPLETE","REOPEN","MOVE_TO_LIST","REORDER_TASK","RENAME_LIST","PREVIEW_DELETE","PREVIEW_CLEAR"];

export function clockPanel(session) {
  const inBreak=session?.state==="On break";
  const active=session && !session.end;
  return panel("Willow office clock",'<div class="split"><span class="kicker">AMERICA/CHICAGO</span>'+pill(session?.state||"Clocked out")+'</div>'+
    '<div class="clock-value" id="clock-net">'+duration(session?.net_ms||0)+'</div>'+
    '<p class="muted">'+(session?e(clockDate(session.start))+" · ":"")+'$45/hour internal office value</p>'+
    '<div class="actions">'+(active?btn(inBreak?"End break / resume":"Start break","clock",inBreak?"resume":"break")+btn("Clock out","clock","out"):
    btn("Clock in","clock","in","primary"))+'</div>'+
    (active?'<details id="clock-notes"><summary>Notes and additional deductions</summary><form id="clock-form">'+
      field("notes","Session notes",session.notes,"textarea")+field("minutes","Additional non-working minutes, excluding recorded breaks",session.manual_seconds/60,"number")+
      '<button class="primary">Save notes and deduction</button></form></details>':"")+
    '<div class="facts">'+[["Gross","clock-gross",duration(session?.gross_ms||0)],["Breaks","clock-breaks",duration(session?.break_ms||0)],
    ["Extra","clock-manual",duration((session?.manual_seconds||0)*1000)],["Net value","clock-value",money((session?.value_numerator||0)/3600000)]]
      .map(([name,id,value])=>'<div><span>'+name+'</span><strong id="'+id+'">'+value+'</strong></div>').join("")+'</div>');
}

export function deskPage(state,scope) {
  const ready=state.tasks.filter(r=>r.effective_lane==="Ready" && r.data.external_status!=="completed").slice(0,3);
  return title("Command center","Office time, next actions and project continuity.")+
    group(clockPanel(state.clock),panel("Next actions", list(ready,r=>'<article class="list-row"><div class="split"><h3>'+e(r.data.title)+'</h3>'+pill(r.effective_priority||"Unranked")+'</div>'+
    '<small>'+(r.data.due?"Due "+e(r.data.due):"No due date")+'</small></article>'),btn("View tasks","page","tasks")))+
    group(panel("Continuity",list(state.records.filter(r=>r.kind==="continuity").slice(0,2)),btn("Quick note","new","note")),
      panel("Latest receipt",state.latest_receipt?receipt(state.latest_receipt):empty("No operations recorded."),btn("Receipt history","page","receipts")));
}
export function timePage(state) {
  return title("Time & value","Willow office sessions in Central Time.")+
    group(clockPanel(state.clock),panel("Session history",list(state.clock_history,s=>'<article class="list-row"><h3>'+e(clockDate(s.start))+'</h3>'+
      '<p>'+duration(s.net_ms)+' net · '+money(s.value_numerator/s.value_denominator)+(s.end?"":" · Active")+'</p>'+
      (s.notes?'<p>'+e(s.notes)+'</p>':"")+'<div class="actions">'+btn("History","clock-history",s.id)+(s.end?btn("Correct notes or deduction","clock-edit",s.id):"")+'</div></article>')));
}
export function tasksPage(state) {
  return title("Tasks & planning","Google Tasks snapshots and local planning.",btn("New local task","new","planning","primary"))+
    panel("Task list",'<div class="table-wrap"><table><thead><tr><th scope="col">Task</th><th scope="col">Priority</th><th scope="col">Lane</th><th scope="col">Due</th><th scope="col">Source status</th><th scope="col">Plan</th></tr></thead><tbody>'+
    state.tasks.map(r=>'<tr><td>'+e(r.data.title)+(r.data.account?'<br><small>'+e(r.data.account+' / '+r.data.list)+'</small>':"")+
     (r.data.url?'<br>'+link(r.data.url,"Google Tasks"):"")+'</td><td>'+pill(r.effective_priority||"Unranked")+'</td><td>'+e(r.effective_lane)+'</td>'+
    '<td>'+e(r.data.due||"Unknown")+'</td><td>'+e(r.data.external_status||"Local plan")+(r.updated?'<br><small>'+e(date(r.updated))+'</small>':"")+'</td>'+
    '<td>'+btn("Edit plan",r.kind==="task"?"plan-override":"edit",r.id)+'</td></tr>').join("")+
    '</tbody></table></div>'+(state.tasks.length?"":empty("Import a Tasks Mirror snapshot or create a local plan.")),btn("Import snapshot","page","inbox"));
}
export function projectsPage(state,worlds=false,scope="") {
  const rows=state.projects.filter(r=>(r.data.type==="World")===worlds).sort((a,b)=>(a.data.order||0)-(b.data.order||0)||a.data.title.localeCompare(b.data.title));
  return title(worlds?"Worlds":"Areas & projects","",btn(worlds?"New world":"New project","new",worlds?"world":"project","primary"))+
    panel(worlds?"World directory":"Project directory",list(rows,r=>'<article class="list-row"><div class="split"><h3>'+e(r.data.title)+'</h3>'+pill(r.data.archived?"Archived":r.data.type)+'</div>'+
    '<small>'+e(r.data.area||"No area")+(r.data.aliases?.length?" · Aliases: "+e(r.data.aliases.join(", ")):"")+'</small>'+
    '<div class="actions">'+btn("Open context","scope",r.id)+btn("Edit","edit",r.id)+
    (worlds?btn("Creative workspace","creative",r.id):"")+'</div></article>'))+
    (worlds && state.projects.some(r=>r.id===scope&&r.data.type==="World")?panel("Current world",btn("Open creative workspace","creative",scope,"primary")):"");
}
export function docsPage(state) {
  return title("Documents & notes","Local records in the selected context.")+
    panel("Workspace records",list(state.records.filter(r=>["note","document","continuity"].includes(r.kind)),r=>record(r)),
    '<div class="actions">'+["note","document","continuity"].map(kind=>btn("New "+label[kind].toLowerCase(),"new",kind)).join("")+'</div>');
}
export function vaultPage(state) {
  return title("Context Vault","Import UTF-8 text or Markdown and choose what a chat can see.")+
    group(panel("Source snapshots",list(state.records.filter(r=>r.kind==="source"),r=>record(r,
      pill(r.data.freshness||"snapshot")+(r.data.freshness!=="removed"&&r.data.body?btn("Use in chat","attach",r.id):""))),
      btn("Import text or Markdown","manual-import","", "primary")),
      panel("Scoped memory",'<div id="memory-list">'+empty("Loading memory…")+'</div>',btn("New memory","memory-new")));
}
export function inboxPage(state) {
  return title("Inbox & handoffs","Review changes before importing or exporting.")+
    panel("Reconciliation",'<form id="import-form" class="fields">'+
      '<label>Import type'+select("source",[["hosted","Hosted hub JSON"],["navigator","Navigator backup JSON"],
       ["mirror","Tasks Mirror CSV / TSV"],["queue","Task Bridge queue CSV / TSV"]])+'</label>'+
      field("account","Original account label (required for Tasks snapshots)")+
      '<label>File<input type="file" name="file" accept=".json,.csv,.tsv,.txt" required></label>'+
      '<label>Delimiter'+select("delimiter",[["csv","CSV"],["tsv","TSV"]])+'</label><button class="primary">Preview import</button></form><div id="import-preview"></div>')+
    group(panel("Task command drafts",list(state.records.filter(r=>r.kind==="draft"),r=>record(r,pill(r.data.reviewed?"Reviewed":"Pending review")+
      (r.data.reviewed?check("export-draft","Select for export",false).replace('name="export-draft"','name="export-draft" value="'+e(r.id)+'"'):btn("Review","review",r.id)))),
      '<div class="actions">'+btn("New command","new","draft")+btn("CSV","export","csv")+btn("TSV","export","tsv")+'</div>'),
      panel("Handoffs",list(state.records.filter(r=>r.kind==="handoff"),r=>record(r,pill(r.data.reviewed?"Reviewed":"Pending review")+
        (r.data.reviewed?check("export-handoff","Include in handoff export",false).replace('name="export-handoff"','name="export-handoff" value="'+e(r.id)+'"'):btn("Review","review",r.id)))),
      '<div class="actions">'+btn("New handoff","new","handoff")+btn("Export selected","export","md")+'</div>'))+
    (state.records.some(r=>r.kind==="archive")?panel("Imported archive",list(state.records.filter(r=>r.kind==="archive"),r=>record(r))):"");
}
export function receiptsPage(items) {
  return title("Receipt history","Local results and provider status.")+
    panel("Operations",'<form id="receipt-filter" class="actions"><input name="q" aria-label="Filter receipts" placeholder="Filter by action or status"><button>Filter</button></form><div id="receipt-list">'+list(items,receipt)+'</div>');
}
export function receiptRows(items){return list(items,receipt);}

export function connectionsPage(info) {
  return title("Connections & settings","Runtime readiness for this local desk.")+
    group(panel("Ollama",'<p>'+pill(info.ollama.state)+'</p>'+empty(info.ollama.models.join(", ")||"Local model chat is unavailable.")+
      btn("Refresh readiness","page","connections")),
      panel("Google Drive",info.drive.length?list(info.drive,a=>'<article class="list-row"><h3>'+e(a.label)+'</h3><p>'+pill(a.state)+'</p>'+
      '<small>'+e(a.last_success?"Last complete refresh "+date(a.last_success):"No successful refresh")+'</small><p>'+e(a.error||"")+'</p>'+
      '<div class="actions">'+btn("Authorize","drive-auth",a.label)+btn("Refresh","drive-refresh")+btn("Disconnect","drive-disconnect",a.label)+'</div></article>'):
      empty("Not configured. Add a Desktop OAuth client and account mapping to config.json, then restart.")))+
    group(panel("Task Bridge v1.3",'<p>'+e(info.bridge)+'</p>'),panel("Navigator",'<p>'+e(info.navigator)+'</p>'+btn("Launch Navigator","navigator")))+
    panel("Storage",'<p>'+e((info.disk_free/1024**3).toFixed(1))+' GiB free on the data drive.</p><p class="muted">Use config.json to change data directory, Ollama profiles, Drive mappings or the Navigator entry. The release guide covers account consent and backup.</p>');
}
export function protocolPage(state) {
  const protocol=state.protocol;
  return title("Third Brain Protocol","Reference and active policy are managed independently.")+
    group(panel("Source reference",'<p>'+e(protocol.data.version)+' · '+pill(protocol.data.status)+'</p><p>'+link(protocol.data.url,"Open source")+'</p>'+
      '<div class="actions">'+btn("Update reference","edit",protocol.id)+btn("Reference history","revisions",protocol.id)+'</div>'),
      panel("Working policy",'<p>'+pill(state.identity)+'</p>'+btn("Admit a working policy","policy")));
}
export function systemsPage(info) {
  const systems=[
    ["Fractal Memory","Available","Project-scoped revisions and lexical recall."],
    ["Storyship","Available","World records, explicit canon approval and scene packets."],
    ["Studio, Librarian, Dream","Available in Advanced","Planning, candidate reviews and inventory intake."],
    ["Noera Navigator",info.navigator==="ready"?"Configured":"Not ready","Separate local application."],
    ["Google Drive",info.drive.length?"See Connections":"Not configured","Read-only cache worker while the desk is running."],
    ["Night / Nerve / voice","Deferred","No scheduled background worker or voice process."],
  ];
  return title("Static Collective Systems","Component readiness in this build.")+
    '<div class="cards three">'+systems.map(([name,state,body])=>panel(name,'<p>'+pill(state)+'</p><p>'+e(body)+'</p>')).join("")+'</div>';
}
export function knowledgePage(state,guideData) {
  const topics=state.records.filter(r=>r.kind==="topic"&&!r.data.archived);
  return title("Knowledge","Compendium topics, paper indexes and QRG ideas.",
     '<div class="actions">'+btn("New topic","new","topic","primary")+btn("QRG idea","new","qrg")+btn("Printable index","print-index")+'</div>')+
    group(panel("Saved topics",list(topics,r=>record(r,pill(r.data.paper_status||"not_started")+
      btn("Printable topic","print-topic",r.id)+" "+e([r.data.book,r.data.page].filter(Boolean).join(" · "))))),
    panel("QRG ideas",list(state.records.filter(r=>r.kind==="qrg"),r=>record(r))))+
    panel("Navigator guides",'<form id="guide-filter" class="actions"><input name="query" type="search" placeholder="Search question, title or steps" aria-label="Search guides">'+
      '<label>Family'+select("family",[["","All families"],...new Set(guideData.guides.map(g=>g.family))])+'</label>'+
      '<label>Maximum time'+select("minutes",[["","Any"],["10","10 minutes"],["20","20 minutes"],["45","45 minutes"]])+'</label><button>Filter guides</button></form><div id="guide-list">'+guideRows(guideData.guides)+'</div>');
}
export function guideRows(guides) {
  return list(guides.map(g=>({id:g.id,data:{title:g.title},...g})),g=>'<article class="list-row"><h3>'+e(g.title)+'</h3><p>'+e(g.question)+'</p><small>'+e(g.family)+' · '+g.minutes+' min</small>'+
    '<div class="actions">'+btn("Printable session","print-guide",g.id)+btn("Save as topic","guide-topic",g.id)+'</div></article>');
}
export const searchPage = items => title("Search results","")+panel("Matches",check("all-contexts","Search all projects and worlds")+list(items,r=>record(r)));
export const revisions = rows => list(rows,r=>'<article class="list-row"><h3>Revision '+e(r.revision)+'</h3><small>'+e(date(r.at))+'</small><pre>'+e(JSON.stringify(r.data||r,null,2))+'</pre></article>');
