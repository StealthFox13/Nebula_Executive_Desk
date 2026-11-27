"""Haunted Novelist: author-owned visual planning and reversible media returns."""
import base64
import binascii
import json
import hashlib
from .storyship import init as story_init, current, latest, save, packet, worldkey, check, txt, fingerprint, now, MEDIA

MAX_PREVIEW=400*1024
MAX_PREVIEW_TOTAL=20*1024*1024
MAX_PLANS=100

def init(db):
    story_init(db)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS studio_plans(
      session TEXT,world TEXT,id TEXT,body TEXT,digest TEXT,at TEXT,PRIMARY KEY(session,world,id));
    CREATE TABLE IF NOT EXISTS studio_previews(
      session TEXT,world TEXT,asset_id TEXT,asset_rev INTEGER,asset_sha TEXT,mime TEXT,bytes BLOB,digest TEXT,
      PRIMARY KEY(session,world,asset_id,asset_rev));
    """)

def board(db,session,world):
    records=current(db,session,world)
    active=[r for r in records if r["state"]!="withdrawn"]
    previews=[{"id":r[0],"revision":r[1],"sha256":r[2]} for r in db.execute(
        "SELECT asset_id,asset_rev,digest FROM studio_previews WHERE session=? AND world=?",(session,world))]
    plans=[{"id":r[0],"medium":json.loads(r[1])["medium"],"title":json.loads(r[1])["scene"]["title"],"at":r[2]}
           for r in db.execute("SELECT id,body,at FROM studio_plans WHERE session=? AND world=? ORDER BY at DESC LIMIT 100",(session,world))]
    return {"records":active,"previews":previews,"plans":plans,
            "audit":audit(active),"coverage":"Current visible revisions, maximum 300 records. No semantic proof."}

def audit(records):
    by_id={r["id"]:r for r in records}
    warnings=[]
    def flag(r,kind,detail):warnings.append({"id":r["id"],"title":r["title"],"kind":kind,"detail":detail})
    for r in records:
        if r["kind"] in ("scene","event") and r["tick"] is None:
            flag(r,"unplaced","No story-clock position declared")
        if r["kind"]=="asset" and r["asset"]["rights"] in ("unknown","restricted"):
            flag(r,"rights","External use requires rights review")
        if r["state"]=="contradiction":flag(r,"contradiction","Author-declared contradiction; do not resolve automatically")
        for link in r["links"]:
            target=by_id.get(link["id"])
            if target is None:flag(r,"missing_or_withdrawn","Linked record not in current active board")
            elif target["revision"]!=link["revision"]:flag(r,"stale_link","Pinned r"+str(link["revision"])+"; current r"+str(target["revision"]))
            if target and r["state"]=="canon" and target["state"]!="canon":
                flag(r,"canon_dependency","Canon record references a noncanon current record; review intentional ambiguity")
    return warnings[:600]

def preview(db,session,world,data):
    asset=latest(db,session,world,data.get("id"))
    check(asset and asset["kind"]=="asset" and asset["state"]!="withdrawn" and asset["revision"]==data.get("revision"),"Select current asset revision")
    mime=data.get("mime")
    check(mime in ("image/jpeg","image/png","image/webp"),"Only raster previews supported")
    raw=data.get("base64")
    check(isinstance(raw,str) and len(raw)<=4*((MAX_PREVIEW+2)//3),"Preview exceeds 400 KiB")
    try:b=base64.b64decode(raw,validate=True)
    except (ValueError,binascii.Error):raise ValueError("Invalid preview encoding")
    check(0<len(b)<=MAX_PREVIEW,"Invalid preview length")
    magic=(b.startswith(b"\xff\xd8\xff") if mime=="image/jpeg" else b.startswith(b"\x89PNG\r\n\x1a\n") if mime=="image/png" else b[:4]==b"RIFF" and b[8:12]==b"WEBP")
    check(magic,"Preview file type mismatch")
    # Thumbnail is a user-declared visual projection, not proof of original asset bytes.
    sha=hashlib.sha256(b).hexdigest()
    db.execute("BEGIN IMMEDIATE")
    try:
        current_asset=latest(db,session,world,asset["id"])
        check(current_asset and current_asset["sha256"]==asset["sha256"],"Asset changed; refresh")
        size=db.execute("SELECT COALESCE(SUM(length(bytes)),0) FROM studio_previews WHERE session=? AND world=?",(session,world)).fetchone()[0]
        prior=db.execute("SELECT length(bytes) FROM studio_previews WHERE session=? AND world=? AND asset_id=? AND asset_rev=?",(session,world,asset["id"],asset["revision"])).fetchone()
        check(prior is None,"Preview already attached to this revision; revise asset to replace")
        check(size+len(b)<=MAX_PREVIEW_TOTAL,"World preview storage limit reached")
        db.execute("INSERT INTO studio_previews VALUES (?,?,?,?,?,?,?,?)",(session,world,asset["id"],asset["revision"],asset["sha256"],mime,b,sha))
        db.commit()
    except Exception:db.rollback();raise
    return {"sha256":sha,"bytes":len(b),"standing":"operator-selected preview; original not authenticated"}

def get_preview(db,session,world,data):
    asset=latest(db,session,world,data.get("id"))
    check(asset and asset["kind"]=="asset" and asset["state"]!="withdrawn" and asset["revision"]==data.get("revision"),"Select current asset revision")
    row=db.execute("SELECT asset_sha,mime,bytes,digest FROM studio_previews WHERE session=? AND world=? AND asset_id=? AND asset_rev=?",(session,world,asset["id"],asset["revision"])).fetchone()
    check(row and row[0]==asset["sha256"] and hashlib.sha256(row[2]).hexdigest()==row[3],"Missing or changed preview")
    return {"mime":row[1],"base64":base64.b64encode(row[2]).decode(),"sha256":row[3]}

def make_plan(db,session,world,data,*,guard=None,after_insert=None):
    source=packet(db,session,world,data.get("id"),data.get("medium"))
    check(source["scene"]["revision"]==data.get("revision"),"Source revision changed")
    beats=data.get("beats",[])
    check(isinstance(beats,list) and len(beats)<=16,"At most 16 storyboard or production beats")
    beats=[txt(x,400) for x in beats]
    notes=data.get("notes","")
    check(isinstance(notes,str) and len(notes)<=1600,"Notes too long")
    body={"schema":"nebula.studio.plan/v1","world":world,"medium":source["medium"],
          "scene":{"id":source["scene"]["id"],"revision":source["scene"]["revision"],"sha256":source["scene"]["sha256"],"title":source["scene"]["title"]},
          "source_packet":source,"beats":beats,"notes":notes,"admission":"none","publication":"none"}
    check(len(json.dumps(body,ensure_ascii=False).encode())<=128*1024,"Plan too large")
    sha=fingerprint(body);rid="plan-"+sha
    db.execute("BEGIN IMMEDIATE")
    try:
        if guard is not None:guard()
        old=db.execute("SELECT id FROM studio_plans WHERE session=? AND world=? AND id=?",(session,world,rid)).fetchone()
        if not old:
            count=db.execute("SELECT count(*) FROM studio_plans WHERE session=? AND world=?",(session,world)).fetchone()[0]
            check(count<MAX_PLANS,"World plan limit reached")
            db.execute("INSERT INTO studio_plans VALUES (?,?,?,?,?,?)",(session,world,rid,json.dumps(body,ensure_ascii=False),sha,now()))
        if after_insert is not None:after_insert(rid)
        db.commit()
    except Exception:db.rollback();raise
    return load_plan(db,session,world,rid)

def load_plan(db,session,world,rid):
    row=db.execute("SELECT body,digest,at FROM studio_plans WHERE session=? AND world=? AND id=?",(session,world,rid)).fetchone()
    check(row is not None,"Plan not in this world")
    body=json.loads(row[0]);check(fingerprint(body)==row[1] and rid=="plan-"+row[1],"Plan fingerprint mismatch")
    return {"id":rid,"plan":body,"sha256":row[1],"at":row[2]}

def return_discovery(db,session,world,data):
    plan=load_plan(db,session,world,data.get("plan_id"))
    source=plan["plan"]["scene"]
    kind=data.get("kind","motif")
    check(kind in ("scene","relationship","motif","rule","event","character","place"),"Return must be a narrative proposal")
    def guard():
        scene=latest(db,session,world,source["id"])
        check(scene and scene["state"]!="withdrawn" and scene["sha256"]==source["sha256"],"Source scene changed; prepare a new plan before returning")
    # New proposed record; never update source scene or canon.
    return save(db,session,world,{"kind":kind,"state":"proposed","title":data.get("title"),
              "text":data.get("text"),"source":"media-return:"+plan["id"],"links":[source["id"]]},guard=guard)

def accidents(db,session,world,data):
    scene=latest(db,session,world,data.get("id"))
    check(scene and scene["kind"] in ("scene","event","relationship") and scene["state"]!="withdrawn","Select active narrative record")
    arc=scene["arc"];remainder=arc.get("remainder","unresolved question not yet declared")
    return {"source":{"id":scene["id"],"revision":scene["revision"],"sha256":scene["sha256"]},
            "baseline":"Keep the scene unchanged.",
            "candidates":[{"lens":"mirror","prompt":"Reverse who initiates the choice, while preserving the declared relationship and its consequences."},
                          {"lens":"negative-space","prompt":"Remove an apparent solution; see whether silence or absence creates a better choice."},
                          {"lens":"media-return","prompt":"Represent the unresolved pressure as a recurring sound or visual motif, then propose one new narrative consequence."}],
            "constraint":"Do not resolve this automatically: "+remainder,
            "test":"Compare continuity, dramatic consequence and author preference with the unchanged scene. Keep rejected options inspectable.",
            "admission":"none","execution":"none"}

def dispatch(db,session,action,data):
    init(db);check(isinstance(data,dict),"Expected studio object")
    world=worldkey(data.get("world"))
    if action=="board":return board(db,session,world)
    if action=="preview":return preview(db,session,world,data)
    if action=="get_preview":return get_preview(db,session,world,data)
    if action=="plan":return make_plan(db,session,world,data)
    if action=="load_plan":return load_plan(db,session,world,data.get("id"))
    if action=="return":return return_discovery(db,session,world,data)
    if action=="accidents":return accidents(db,session,world,data)
    raise ValueError("Unknown studio action")
