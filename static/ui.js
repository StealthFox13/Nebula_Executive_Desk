export const $ = (selector, root=document) => root.querySelector(selector);
export const $$ = (selector, root=document) => [...root.querySelectorAll(selector)];
export const e = (value="") => String(value ?? "").replace(/[&<>"']/g, ch => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[ch]);
export const btn = (name,action,id="",cls="") => '<button type="button" class="'+e(cls)+'" data-action="'+e(action)+'" data-id="'+e(id)+'">'+e(name)+'</button>';
export const empty = (message) => '<p class="empty">'+e(message)+'</p>';
export const pill = (value) => '<span class="pill">'+e(value)+'</span>';
export const link = (value,label=value) => /^https:\/\/[^ ]+$/i.test(value || "") ? '<a href="'+e(value)+'" target="_blank" rel="noopener noreferrer">'+e(label)+'</a>' : e(value || "");
export const select = (name, values, selected="") => '<select name="'+e(name)+'">'+values.map(value=>{
  const [key,label]=Array.isArray(value)?value:[value,value];
  return '<option value="'+e(key)+'"'+(key===selected?' selected':'')+'>'+e(label)+'</option>';
}).join("")+'</select>';
export const field = (name,label,value="",type="text") => '<label>'+e(label)+(type==="textarea"?
  '<textarea name="'+e(name)+'" rows="4">'+e(value)+'</textarea>':
  '<input name="'+e(name)+'" type="'+e(type)+'" value="'+e(value)+'">')+'</label>';
export const check = (name,label,value=false) => '<label class="inline"><input type="checkbox" name="'+e(name)+'"'+(value?' checked':'')+'>'+e(label)+'</label>';
export const title = (name,description="",action="") => '<div class="page-title"><div><h1>'+e(name)+'</h1>'+(description?'<p class="muted">'+e(description)+'</p>':"")+'</div>'+action+'</div>';
export const panel = (heading,content,actions="") => '<section class="panel"><div class="split"><h2>'+e(heading)+'</h2>'+actions+'</div>'+content+'</section>';
export const date = (x) => x? new Intl.DateTimeFormat("en-US",{timeZone:"America/Chicago",dateStyle:"medium",timeStyle:"short"}).format(new Date(x))+" CT":"";
export const clockDate = (x) => x?new Intl.DateTimeFormat("en-US",{timeZone:"America/Chicago",month:"short",day:"numeric",hour:"numeric",minute:"2-digit",timeZoneName:"short"}).format(new Date(x)):"";
export const duration = (v) => {
  const t=Math.floor(Math.max(0,v)/1000);
  return [Math.floor(t/3600),Math.floor(t%3600/60),t%60].map(v=>String(v).padStart(2,"0")).join(":");
};
export const money = (v) => new Intl.NumberFormat("en-US",{style:"currency",currency:"USD"}).format(v);
export const formValues = form => Object.fromEntries(new FormData(form));
export const op = () => crypto.randomUUID();
export async function get(route,params={}) {
  const response=await fetch("/api/"+route+"?"+new URLSearchParams(params));
  const result=await response.json();
  if(!response.ok) throw Error(result.error || "Local request failed");
  return result;
}
export async function post(route,data={}) {
  const response=await fetch("/api/"+route,{method:"POST",headers:{"Content-Type":"application/json",
    "X-Nebula-Token":$('meta[name="local-token"]').content},body:JSON.stringify({...data,op:data.op??op()})});
  const result=await response.json();
  if(!response.ok) throw Error(result.error || "Local save failed");
  return result;
}
export function download(name,content,type="text/plain") {
  const url=URL.createObjectURL(new Blob([content],{type}));
  const a=document.createElement("a");
  a.href=url;a.download=name;a.click();
  setTimeout(()=>URL.revokeObjectURL(url),3000);
}
