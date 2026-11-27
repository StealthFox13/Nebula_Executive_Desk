"""Local author-owned story worlds and cross-media planning packets."""
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone

KINDS=("character","place","event","scene","relationship","asset","motif","rule","edition")
STATES=("proposed","canon","rumor","contradiction","unknown","withdrawn")
MEDIA=("novel","comic","film","audio_drama","game","illustration","print","digital","crawler","archive")
KEY=re.compile(r"[A-Za-z0-9_-]{1,80}")
ID=re.compile(r"s-[0-9a-f]{32}")
def check(ok,message):
    if not ok: raise ValueError(message)
def txt(v,n):
    check(isinstance(v,str) and 0<len(v.strip())<=n,"Missing or excessive text")
    return v.strip()
def fingerprint(v):
    return hashlib.sha256(json.dumps(v,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def now(): return datetime.now(timezone.utc).isoformat()
def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS story_revisions(
    session TEXT,world TEXT,id TEXT,rev INTEGER,body TEXT,digest TEXT,at TEXT,
    PRIMARY KEY(session,world,id,rev))""")
    db.commit()
def worldkey(w):
    check(isinstance(w,str) and KEY.fullmatch(w),"Use a world key of letters, digits, underscores or hyphens")
    return w
def unpack(r):
    b=json.loads(r["body"])
    check(fingerprint(b)==r["digest"],"Story fingerprint mismatch")
    return {**b,"sha256":r["digest"],"at":r["at"]}
def latest(db,session,world,rid):
    row=db.execute("SELECT * FROM story_revisions WHERE session=? AND world=? AND id=? ORDER BY rev DESC LIMIT 1",(session,world,rid)).fetchone()
    return unpack(row) if row else None
def current(db,session,world):
    return [unpack(r) for r in db.execute("""SELECT r.* FROM story_revisions r WHERE session=? AND world=? AND rev=(
    SELECT MAX(rev) FROM story_revisions x WHERE x.session=r.session AND x.world=r.world AND x.id=r.id)
    ORDER BY at DESC,id LIMIT 300""",(session,world))]
def history(db,session,world,rid):
    check(isinstance(rid,str) and ID.fullmatch(rid),"Invalid record ID")
    return [unpack(r) for r in db.execute("SELECT * FROM story_revisions WHERE session=? AND world=? AND id=? ORDER BY rev DESC LIMIT 50",(session,world,rid))]
def save(db,session,world,data,*,guard=None,after_insert=None):
    init(db);worldkey(world)
    check(isinstance(data,dict),"Expected record object")
    kind,state=data.get("kind"),data.get("state","proposed")
    check(kind in KINDS and state in STATES,"Invalid record kind or state")
    check(state!="canon" or data.get("author_approve") is True,"Canon requires explicit author approval")
    title=txt(data.get("title"),120);body=txt(data.get("text"),2400)
    source=txt(data.get("source","owner draft"),240)
    rid=data.get("id");expected=data.get("expected",0)
    check(type(expected) is int and expected>=0,"Invalid expected revision")
    if rid is None: rid="s-"+uuid.uuid4().hex;check(expected==0,"New record requires revision zero")
    else: check(isinstance(rid,str) and ID.fullmatch(rid) and expected>0,"Existing record requires revision")
    links=data.get("links",[])
    check(isinstance(links,list) and len(links)<=12 and all(isinstance(x,str) and ID.fullmatch(x) for x in links),"Invalid links")
    check(len(set(links))==len(links) and rid not in links,"Duplicate or self link")
    # Optional story clock and viewpoint: a cut only returns records explicitly encountered by that viewpoint.
    tick=data.get("tick")
    check(tick is None or type(tick) is int and 0<=tick<=1000000,"Invalid story tick")
    known=data.get("known",{})
    check(isinstance(known,dict) and len(known)<=24 and all(isinstance(k,str) and KEY.fullmatch(k) and type(v) is int and 0<=v<=1000000 for k,v in known.items()),"Invalid viewpoint encounter ticks")
    arc=data.get("arc",{})
    check(isinstance(arc,dict) and set(arc)<=set(("desire","relationship","conflict","choice","consequence","remainder")),"Invalid relationship arc")
    arc={k:txt(v,500) for k,v in arc.items()}
    asset=data.get("asset")
    if kind=="asset":
        check(isinstance(asset,dict),"Asset metadata required")
        sha=asset.get("sha256","")
        check(isinstance(sha,str) and (sha=="" or re.fullmatch(r"[0-9a-f]{64}",sha)),"Invalid asset fingerprint")
        rights=asset.get("rights","unknown")
        check(rights in ("unknown","owner-declared","licensed","restricted"),"Invalid rights")
        asset={"locator":txt(asset.get("locator"),500),"media":txt(asset.get("media","image"),80),
               "sha256":sha,"rights":rights}
    else: check(asset is None,"Only asset records may hold asset metadata")
    db.execute("BEGIN IMMEDIATE")
    try:
        if guard is not None:guard()
        prior=latest(db,session,world,rid)
        check((prior["revision"] if prior else 0)==expected,"Stale or out-of-world record")
        check(not prior or prior["kind"]==kind,"Record kind cannot change")
        check(prior or len(current(db,session,world))<300,"World record limit reached")
        refs=[]
        for link in links:
            target=latest(db,session,world,link)
            check(target is not None,"Links must stay in this world")
            refs.append({"id":link,"revision":target["revision"],"sha256":target["sha256"]})
        record={"id":rid,"revision":expected+1,"kind":kind,"state":state,"title":title,"text":body,
                "source":source,"tick":tick,"known":known,"arc":arc,"asset":asset,"links":refs,
                "previous_sha256":prior["sha256"] if prior else None}
        db.execute("INSERT INTO story_revisions VALUES (?,?,?,?,?,?,?)",(session,world,rid,expected+1,json.dumps(record,ensure_ascii=False),fingerprint(record),now()))
        if after_insert is not None:after_insert(rid)
        db.commit()
    except Exception:db.rollback();raise
    return latest(db,session,world,rid)
def lookout(db,session,world,viewpoint,tick):
    check(isinstance(viewpoint,str) and KEY.fullmatch(viewpoint) and type(tick) is int and 0<=tick<=1000000,"Invalid scene cut")
    return [r for r in current(db,session,world) if r["state"]!="withdrawn" and
            r["tick"] is not None and r["tick"]<=tick and r["known"].get(viewpoint,1000001)<=tick]
def packet(db,session,world,scene_id,media,viewpoint=None,tick=None):
    check(media in MEDIA,"Unknown medium")
    scene=latest(db,session,world,scene_id)
    check(scene and scene["kind"] in ("scene","event","relationship") and scene["state"]!="withdrawn","Select a scene, event or relationship")
    # Author-facing packet can see declared source records. Viewpoint cut is a separate projection.
    linked=[]
    for ref in scene["links"]:
        row=db.execute("SELECT * FROM story_revisions WHERE session=? AND world=? AND id=? AND rev=?",(session,world,ref["id"],ref["revision"])).fetchone()
        check(row is not None,"Missing linked revision")
        item=unpack(row);check(item["sha256"]==ref["sha256"],"Link fingerprint mismatch")
        latest_item=latest(db,session,world,ref["id"])
        if item["state"]!="withdrawn" and latest_item["state"]!="withdrawn":
            linked.append({"record":item,"current_revision":latest_item["revision"],"stale":latest_item["revision"]!=item["revision"]})
    prompts={"novel":"Write a scene with interiority, viewpoint and consequence.","comic":"Plan panels, silhouettes, gutters and speech economy.",
             "film":"Plan shots, staging, duration and sound.","audio_drama":"Plan dialogue, sonic cues, silence and transitions.",
             "game":"Plan player choices, state transitions and consequences.","illustration":"Plan composition, visual anchors and negative space.",
             "print":"Plan physical edition, trim, proof and rights.","digital":"Plan accessible navigation and digital edition.",
             "crawler":"Plan addressable text fragments and provenance.","archive":"Plan a frozen source snapshot and lineage."}
    visible=None if viewpoint is None else lookout(db,session,world,viewpoint,tick)
    result={"schema":"nebula.storyship.packet/v1","world":world,"medium":media,"scene":scene,
            "linked":linked,"viewpoint_cut":visible,"direction":prompts[media],
            "invariant":"Preserve the declared relationship, choice, consequence and unresolved remainder; list deliberate departures.",
            "review":["Check canon and continuity","Identify missing or stale assets","Review rights before external use","Record what the medium changes"],
            "admission":"none","publication":"none","rendered":False}
    return {**result,"sha256":fingerprint(result)}
def dispatch(db,session,action,data):
    init(db);check(isinstance(data,dict),"Expected story object")
    if action=="worlds":return {"worlds":[r[0] for r in db.execute("SELECT DISTINCT world FROM story_revisions WHERE session=? ORDER BY world LIMIT 100",(session,))]}
    world=worldkey(data.get("world"))
    if action=="save":return save(db,session,world,data.get("record"))
    if action=="list":return {"world":world,"records":current(db,session,world)}
    if action=="history":return {"history":history(db,session,world,data.get("id"))}
    if action=="lookout":return {"visible":lookout(db,session,world,data.get("viewpoint"),data.get("tick"))}
    if action=="packet":return packet(db,session,world,data.get("id"),data.get("medium"),data.get("viewpoint"),data.get("tick"))
    raise ValueError("Unknown Storyship action")
