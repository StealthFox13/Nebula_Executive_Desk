// Shared priority contract: the lower the number, the higher the consequence.
export const PRIORITIES = [
 {code:'P1',label:'Critical',rule:'Immediate attention: a verified imminent commitment, client-service failure, or major consequence needs action.'},
 {code:'P2',label:'High',rule:'Important work to schedule next: protects commitments, revenue, or unblocks a significant project.'},
 {code:'P3',label:'Normal',rule:'Planned operational work: useful progress with no immediate high consequence.'},
 {code:'P4',label:'Low',rule:'Useful improvement: schedule after current commitments and higher-impact work.'},
 {code:'P5',label:'Someday',rule:'Optional exploration or backlog: keep for review without treating it as a commitment.'}
];
export function validPriority(value){return value===''||value==null||PRIORITIES.some(p=>p.code===value)}
export function normalizePriority(value){return PRIORITIES.some(p=>p.code===value)?value:''}
export function priorityFromText(text){return String(text||'').match(/^\s*\[?(P[1-5])\b/i)?.[1]?.toUpperCase()||''}
export function resolvePriority(task,plans){
 const matches=plans.filter(r=>r.payload.taskId===task.taskId&&r.payload.listId===task.listId);
 matches.sort((a,b)=>String(b.updated).localeCompare(String(a.updated)));
 const latest=matches.find(r=>r.payload.prioritySource==='owner')||matches[0];
 if(latest&&Object.hasOwn(latest.payload,'priority'))return normalizePriority(latest.payload.priority);
 return normalizePriority(task.priority)||priorityFromText(task.body);
}
export function compareTasks(a,b){
 const rank=p=>normalizePriority(p)?Number(p.slice(1)):6;
 const diff=rank(a.priority)-rank(b.priority);if(diff)return diff;
 // A missing/invalid deadline stays unknown. Do not invent urgency.
 const due=t=>{if(!/^\d{4}-\d{2}-\d{2}$/.test(t.due||''))return Infinity;const n=Date.parse(t.due);return Number.isFinite(n)?n:Infinity};
 const da=due(a),db=due(b);if(da!==db)return da<db?-1:1;
 return String(a.title||'').localeCompare(String(b.title||''));
}
export function notesWithPriority(notes,priority){
 const clean=String(notes||'').replace(/^\s*\[?P[1-5]\]?\s*(?:\||—|:|-)\s*/i,'');
 const p=normalizePriority(priority);return p?`${p} | ${clean}`:String(notes||'');
}
