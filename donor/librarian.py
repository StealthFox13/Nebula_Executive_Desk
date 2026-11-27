"""Local creative inventory; no browser-side arbitrary filesystem reads."""
import argparse
import hashlib
import json
import os
import re
import stat
from pathlib import Path
from .storyship import check, txt, fingerprint, now, worldkey, save, init as story_init

TYPES={**{x:"image" for x in (".jpg",".jpeg",".png",".webp",".gif",".tif",".tiff",".bmp",".svg")},
       **{x:"manuscript" for x in (".txt",".md",".docx",".pdf",".epub",".rtf",".odt")},
       **{x:"audio" for x in (".wav",".mp3",".flac",".ogg",".m4a",".mid",".midi")},
       **{x:"video" for x in (".mp4",".mov",".webm",".mkv")},
       **{x:"design" for x in (".psd",".kra",".blend",".xcf")}}
MAX_FILE=256*1024*1024
MAX_BYTES=2*1024**3
MAX_QUEUE=5000
FIELDS=("collection","chapter","character","location","medium","ignore")
def init(db):
    story_init(db)
    db.execute("""CREATE TABLE IF NOT EXISTS library_items(
    session TEXT,world TEXT,id TEXT,body TEXT,digest TEXT,at TEXT,status TEXT,record_id TEXT,
    PRIMARY KEY(session,world,id))""")
    db.commit()
def infer(relative,layout):
    check(isinstance(relative,str) and 0<len(relative)<=500 and not any(c in relative for c in ("\x00","\\",":")),"Invalid relative path")
    parts=relative.split("/")
    check(all(p not in ("",".","..") and not p.startswith(".") for p in parts),"Hidden or invalid path")
    check(isinstance(layout,str),"Invalid layout")
    fields=[] if layout in ("","none") else layout.split("/")
    useful=[f for f in fields if f!="ignore"]
    check(len(fields)<=8 and all(f in FIELDS for f in fields) and len(set(useful))==len(useful),"Invalid folder layout")
    title=re.sub(r"^\d{1,3}[\s._-]+","",Path(parts[-1]).stem).replace("_"," ").strip()[:120] or "Untitled"
    result={"title":title}
    folders=parts[1:-1]
    if len(folders)>=len(fields) and fields:
        for field,part in zip(fields,folders[-len(fields):]):
            if field!="ignore":result[field]=part[:120]
    return result
def normalize(item,layout,origin):
    check(isinstance(item,dict),"Invalid observation")
    relative=item.get("relative");meta=infer(relative,layout)
    media=TYPES.get(Path(relative).suffix.lower())
    check(media is not None,"Unsupported extension")
    digest=item.get("sha256");size=item.get("bytes")
    check(isinstance(digest,str) and re.fullmatch(r"[0-9a-f]{64}",digest),"Invalid SHA-256")
    check(type(size) is int and 0<=size<=MAX_FILE,"File exceeds scan bounds")
    locator=txt(item.get("locator",relative),500) if origin=="cli" else "selected-folder:"+relative
    return {"relative":relative,"locator":locator,"sha256":digest,"bytes":size,"media":media,
            "origin":origin,"standing":"local scan observation" if origin=="cli" else "browser-reported observation; server did not read file",
            "metadata":meta,"layout":layout}
def stage(db,session,world,items,layout="none",origin="browser"):
    init(db);worldkey(world)
    check(isinstance(items,list) and 1<=len(items)<=100,"Stage 1–100 observations per batch")
    normalized=[normalize(i,layout,origin) for i in items]
    db.execute("BEGIN IMMEDIATE")
    try:
        count=db.execute("SELECT COUNT(*) FROM library_items WHERE session=? AND world=?",(session,world)).fetchone()[0]
        added=0;existing=0
        for item in normalized:
            digest=fingerprint(item);rid="lib-"+digest
            if db.execute("SELECT 1 FROM library_items WHERE session=? AND world=? AND id=?",(session,world,rid)).fetchone():existing+=1;continue
            check(count+added<MAX_QUEUE,"World inventory full; batch rolled back")
            db.execute("INSERT INTO library_items VALUES (?,?,?,?,?,?,?,?)",(session,world,rid,json.dumps(item,ensure_ascii=False),digest,now(),"held",None));added+=1
        db.commit()
    except Exception:db.rollback();raise
    return {"added":added,"existing":existing,"admission":"none"}
def decode(row):
    item=json.loads(row["body"])
    check(fingerprint(item)==row["digest"] and row["id"]=="lib-"+row["digest"],"Inventory fingerprint mismatch")
    return {"id":row["id"],"item":item,"status":row["status"],"record_id":row["record_id"],"at":row["at"]}
def search(db,session,world,data):
    query=data.get("query","");media=data.get("media","all");status=data.get("status","held");offset=data.get("offset",0)
    check(isinstance(query,str) and len(query)<=200 and media in ("all",*set(TYPES.values())) and status in ("all","held","registered","rejected") and type(offset) is int and 0<=offset<MAX_QUEUE,"Invalid filter")
    rows=[decode(r) for r in db.execute("SELECT * FROM library_items WHERE session=? AND world=? ORDER BY at,id LIMIT ?",(session,world,MAX_QUEUE))]
    groups={}
    for r in rows:groups.setdefault(r["item"]["sha256"],set()).add(r["item"]["locator"])
    terms=re.findall(r"\w+",query.casefold());hits=[]
    for r in rows:
        i=r["item"];hay=(i["relative"]+" "+json.dumps(i["metadata"],ensure_ascii=False)).casefold()
        if (media=="all" or i["media"]==media) and (status=="all" or r["status"]==status) and all(t in hay for t in terms):
            hits.append({**r,"distinct_paths_observed":len(groups[i["sha256"]])})
    return {"total":len(hits),"inventory":len(rows),"offset":offset,"items":hits[offset:offset+50],"duplicate_groups":sum(len(g)>1 for g in groups.values()),
            "notice":"Exact digest equality of reported observations, not current-file verification; oldest first."}
def review(db,session,world,rid,decision,metadata=None):
    check(isinstance(rid,str) and re.fullmatch(r"lib-[0-9a-f]{64}",rid),"Invalid inventory ID")
    check(decision in ("register","reject"),"Explicit review required")
    def held():
        row=db.execute("SELECT * FROM library_items WHERE session=? AND world=? AND id=?",(session,world,rid)).fetchone()
        check(row is not None and row["status"]=="held","No held item in this world")
        return decode(row)
    item=held()["item"]
    def finish(record_id):
        n=db.execute("UPDATE library_items SET status=?,record_id=? WHERE session=? AND world=? AND id=? AND status='held'",("registered" if record_id else "rejected",record_id,session,world,rid)).rowcount
        check(n==1,"Review conflict")
    if decision=="reject":
        with db:finish(None)
        return {"id":rid,"status":"rejected"}
    meta=dict(item["metadata"])
    if metadata is not None:
        check(isinstance(metadata,dict) and set(metadata)<=set(("title",*FIELDS[:-1])),"Invalid metadata fields")
        for k,v in metadata.items():
            check(isinstance(v,str) and len(v)<=120,"Invalid metadata text")
            meta[k]=v.strip()
    title=txt(meta.get("title"),120)
    record=save(db,session,world,{"kind":"asset","state":"proposed","title":title,
        "text":"Inventory "+item["media"]+"; "+str(item["bytes"])+" bytes. Reviewed labels: "+json.dumps(meta,ensure_ascii=False)+". Content and rights not verified.",
        "source":"librarian:"+rid,"asset":{"locator":item["locator"],"media":item["media"],"rights":"unknown","sha256":item["sha256"]}},
        guard=held,after_insert=finish)
    return {"id":rid,"status":"registered","record_id":record["id"]}
def dispatch(db,session,action,data):
    init(db);check(isinstance(data,dict),"Expected inventory object");world=worldkey(data.get("world"))
    if action=="stage":return stage(db,session,world,data.get("items"),data.get("layout","none"))
    if action=="search":return search(db,session,world,data)
    if action=="review":
        entries=data.get("entries")
        check(isinstance(entries,list) and 1<=len(entries)<=20 and all(isinstance(i,dict) for i in entries),"Select 1–20 items")
        decision=data.get("decision");check(decision in ("register","reject"),"Invalid decision")
        results=[]
        for e in entries:
            try:results.append(review(db,session,world,e.get("id"),decision,e.get("metadata")))
            except ValueError as err:results.append({"id":e.get("id"),"status":"held_or_unavailable","error":str(err)})
        return {"results":results,"notice":"Each item is atomic; batch may partially succeed. No file moved or deleted."}
    raise ValueError("No arbitrary filesystem operation")
def unsafe(s):
    return stat.S_ISLNK(s.st_mode) or bool(getattr(s,"st_file_attributes",0)&0x400)
def scan(root,limit=1000):
    check(type(limit) is int and 1<=limit<=1000,"Invalid scan limit")
    root=Path(root).absolute()
    check(root.is_dir() and not any(unsafe(p.lstat()) for p in (root,*root.parents)),"Choose an ordinary local directory")
    stack=[root];items=[];entries=0;used=0;skips=0;stop=None
    while stack and not stop:
        folder=stack.pop()
        try:
            if unsafe(folder.lstat()):skips+=1;continue
            with os.scandir(folder) as children:
                for child in children:
                    entries+=1
                    if entries>10000:stop="entry_limit";break
                    if child.name.startswith("."):skips+=1;continue
                    p=Path(child.path)
                    try:
                        s=p.lstat()
                        if unsafe(s):skips+=1;continue
                        if stat.S_ISDIR(s.st_mode):
                            if len(p.relative_to(root).parts)<24:stack.append(p)
                            else:skips+=1
                            continue
                        if not stat.S_ISREG(s.st_mode) or p.suffix.lower() not in TYPES or s.st_size>MAX_FILE or len(str(p))>500:skips+=1;continue
                        if len(items)>=limit:stop="file_limit";break
                        if used+s.st_size>MAX_BYTES:stop="byte_limit";break
                        used+=s.st_size;h=hashlib.sha256();count=0
                        fd=os.open(p,os.O_RDONLY|getattr(os,"O_BINARY",0)|getattr(os,"O_NOFOLLOW",0))
                        with os.fdopen(fd,"rb") as f:
                            before=os.fstat(f.fileno())
                            signature=lambda x:(x.st_dev,x.st_ino,x.st_size,x.st_mtime_ns)
                            def fd_matches(x):
                                return (stat.S_ISREG(x.st_mode) and x.st_size==s.st_size and x.st_mtime_ns==s.st_mtime_ns and
                                        (not x.st_ino or not s.st_ino or (x.st_dev,x.st_ino)==(s.st_dev,s.st_ino)))
                            check(fd_matches(before) and signature(p.lstat())==signature(s),"File changed")
                            while True:
                                b=f.read(1024*1024)
                                if not b:break
                                count+=len(b);check(count<=s.st_size,"File grew");h.update(b)
                            check(count==s.st_size and fd_matches(os.fstat(f.fileno())) and signature(p.lstat())==signature(s),"File changed")
                        relative=root.name+"/"+p.relative_to(root).as_posix()
                        infer(relative,"none")
                        items.append({"relative":relative,"locator":str(p),"bytes":s.st_size,"sha256":h.hexdigest()})
                    except (OSError,ValueError):skips+=1
        except OSError:skips+=1
    return {"items":items,"entries":min(entries,10000),"bytes_charged":used,"skips":skips,"stop":stop,"coverage":"bounded, not exhaustive"}
def main():
    from nebula import Store
    p=argparse.ArgumentParser();p.add_argument("root",type=Path);p.add_argument("--world",required=True);p.add_argument("--session",default="default");p.add_argument("--layout",default="none");p.add_argument("--limit",type=int,default=1000);p.add_argument("--home",type=Path,default=Path.home()/".nebula-local")
    a=p.parse_args();worldkey(a.session);worldkey(a.world)
    result=scan(a.root,a.limit);items=result.pop("items");store=Store(a.home)
    try:
        batches=[stage(store.db,a.session,a.world,items[i:i+100],a.layout,"cli") for i in range(0,len(items),100)]
        print(json.dumps({**result,"added":sum(b["added"] for b in batches),"existing":sum(b["existing"] for b in batches)},indent=2))
    finally:store.close()
if __name__=="__main__":main()
