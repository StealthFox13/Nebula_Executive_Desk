"""Portable database snapshots, verified restore, and donor-copy migration."""
import json
from contextlib import closing
import sqlite3
from scratch import working_directory
import zipfile
from pathlib import Path

from donor import dream, fractal, librarian, owner_identity, storyship, studio
from store import ROOT, SCHEMA, atomic, initialize, key, now, opened, pack, save, sha, write

TABLES = {"turns","documents","receipts","memory_revisions","story_revisions",
          "studio_previews","studio_plans","dream_experiments","dream_candidates","librarian_inventory"}


def db_stats(db):
    if db.execute("PRAGMA integrity_check").fetchone()[0]!="ok" or db.execute("PRAGMA foreign_key_check").fetchone():
        raise ValueError("SQLite integrity or foreign key check failed.")
    counts={}
    for table in ("records","revisions","receipts","clock_sessions","clock_breaks","clock_history","local_settings"):
        counts[table]=db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
    return {"schema":db.execute("PRAGMA user_version").fetchone()[0],"counts":counts}


def snapshot(source, target):
    with closing(sqlite3.connect(target)) as copy:
        source.backup(copy)
        return db_stats(copy)


def backup(root, destination, config):
    destination=Path(destination).resolve()
    destination.parent.mkdir(parents=True,exist_ok=True)
    import os
    with working_directory(destination.parent,".snapshot-") as working:
        working=Path(working)
        database=working/"desk.sqlite3"
        with opened(root) as source:
            stats=snapshot(source,database)
        manifest={**stats,"format":"bladed-bolt/backup-v1","created":now(),"sha256":sha(database.read_bytes())}
        portable={k:v for k,v in config.items() if k in {"port","ollama","navigator"}}
        portable["drive"]={**{k:v for k,v in config.get("drive",{}).items() if k!="accounts"},"enabled":False,
                           "accounts":[{k:v for k,v in a.items() if k in {"label","folders","client_id"}}
                                       for a in config.get("drive",{}).get("accounts",[])]}
        pending=working/"portable.zip"
        with zipfile.ZipFile(pending,"w",zipfile.ZIP_DEFLATED) as archive:
            archive.write(database,"desk.sqlite3")
            archive.writestr("manifest.json",pack(manifest))
            archive.writestr("config.portable.json",pack(portable))
        with destination.open("xb") as output, pending.open("rb") as source:
            import shutil
            shutil.copyfileobj(source,output)
            output.flush()
            os.fsync(output.fileno())
    return manifest


def restore(source, destination, upgrade=False):
    destination=Path(destination).resolve()
    if destination.exists():
        raise ValueError("Restore requires a new directory.")
    temporary=working_directory(destination.parent,".restore-")
    try:
        working=temporary.__enter__()
        with zipfile.ZipFile(source) as archive:
            if sorted(archive.namelist())!=["config.portable.json","desk.sqlite3","manifest.json"]:
                raise ValueError("Unexpected backup entries.")
            if archive.getinfo("desk.sqlite3").file_size>12*1024**3:
                raise ValueError("Database exceeds the restore limit.")
            manifest=json.loads(archive.read("manifest.json"))
            if manifest.get("format")!="bladed-bolt/backup-v1":
                raise ValueError("Unsupported backup format.")
            database=working/"desk.sqlite3"
            digest=__import__("hashlib").sha256()
            with archive.open("desk.sqlite3") as stream,database.open("xb") as f:
                while chunk:=stream.read(1024*1024):
                    digest.update(chunk)
                    f.write(chunk)
            if digest.hexdigest()!=manifest["sha256"]:
                raise ValueError("Backup database digest does not match.")
            (working/"config.portable.json").write_bytes(archive.read("config.portable.json"))
        with opened(working) as db:
            stats=db_stats(db)
        if stats != {k:manifest[k] for k in ("schema","counts")}:
            raise ValueError("Backup schema or counts differ from the manifest.")
        if upgrade and stats["schema"]==1 and SCHEMA==2:
            with opened(working) as db:
                db.executescript("BEGIN IMMEDIATE;\n"+(ROOT/"migrations/002.sql").read_text(encoding="utf-8")+"\nCOMMIT;")
        if upgrade and stats["schema"] not in {1,SCHEMA}:
            raise ValueError("No migration path for the backup schema.")
        # Reserve final destination exclusively before exposing any restored files.
        destination.mkdir()
        for file in working.iterdir():
            file.replace(destination/file.name)
        with opened(destination) as db:
            return db_stats(db)
    finally:
        temporary.__exit__(None,None,None)


def donor_preview(source):
    source=Path(source).resolve()
    database=source/"state.sqlite3"
    if not database.is_file() or database.is_symlink():
        raise ValueError("Choose a copied donor data directory containing state.sqlite3.")
    db=sqlite3.connect(database.as_uri()+"?mode=ro",uri=True)
    db.row_factory=sqlite3.Row
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        present={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        detail={t:db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in sorted(TABLES & present)}
        unknown=sorted(present-TABLES)
    finally:
        db.close()
    bundle=owner_identity.load_bundle(source)
    history=source/"identity-history"
    history_files=[owner_identity.validate(json.loads(file.read_text(encoding="utf-8")))
                   for file in sorted(history.glob("*.json")) if file.is_file() and not file.is_symlink()]
    return {"tables":detail,"unmapped_tables":unknown,"identity":bool(bundle),"identity_history":len(history_files)},bundle,history_files


def donor_copy(source,dest,apply=False):
    source,dest=Path(source).resolve(),Path(dest).resolve()
    if dest.exists():
        raise ValueError("Donor migration requires a new destination.")
    details,identity,identity_history=donor_preview(source)
    if not apply:
        return details
    dest.parent.mkdir(parents=True,exist_ok=True)
    with working_directory(dest.parent,".donor-") as work:
        work=Path(work)
        new=work/"new"
        initialize(new)
        original=sqlite3.connect((source/"state.sqlite3").as_uri()+"?mode=ro",uri=True)
        with closing(sqlite3.connect(work/"donor.sqlite")) as copy:
            try:
                original.backup(copy)
            finally:
                original.close()
        immutable=sqlite3.connect((work/"donor.sqlite").as_uri()+"?mode=ro",uri=True)
        immutable.execute("PRAGMA trusted_schema=OFF")
        immutable.row_factory=sqlite3.Row
        try:
            with opened(new) as db:
                fractal.Memory(db)
                storyship.init(db)
                studio.init(db)
                dream.init(db)
                librarian.init(db)
                def import_rows():
                    for table in set(details["tables"])-{"turns","documents","receipts"}:
                        target=[r[1] for r in db.execute(f"PRAGMA table_info({table})")]
                        if not target:
                            continue
                        for row in immutable.execute(f"SELECT * FROM {table}"):
                            if set(target)!=set(row.keys()):
                                raise ValueError(f"Donor table layout differs for {table}.")
                            values=[row[col] for col in target]
                            session=row["session"] if "session" in target else "default"
                            project=ensure_project(db,session)
                            if "world" in target:
                                world=row["world"]
                                project=ensure_project(db,session,world)
                            if "session" in target:
                                # Donor hashes use original session keys. Preserve all donor keys;
                                # a local mapping connects new UI scopes to them.
                                db.execute("INSERT OR REPLACE INTO local_settings VALUES(?,?)",
                                           ("donor:"+project,pack({"session":session,"world":row["world"] if "world" in target else ""})))
                            marks=",".join("?" for _ in target)
                            db.execute(f"INSERT INTO {table} VALUES({marks})",values)
                    for table,kind in (("turns","message"),("documents","source"),("receipts","archive")):
                        if table not in details["tables"]:
                            continue
                        for row in immutable.execute(f"SELECT * FROM {table}"):
                            r=dict(row)
                            project=ensure_project(db,r["session"])
                            data={**r,"title":r.get("source") or r.get("role") or "Donor receipt",
                                  "body":r.get("content",""),"origin":"nebula-local-0.20.0"}
                            if kind=="source":
                                data.update(provider="donor",sha256=r["digest"],freshness="imported_snapshot")
                            save(db,key("donor",table,r),kind,project,data,0)
                    if identity:
                        db.execute("INSERT INTO local_settings VALUES('active_identity',?)",(pack(identity),))
                    if identity_history:
                        db.execute("INSERT INTO local_settings VALUES('identity_history',?)",(pack(identity_history),))
                    return {"counts":details}
                write(db,"donor_copy",{"op":"donor-copy", "source":"nebula-local-0.20.0"},import_rows)
                db_stats(db)
        finally:
            immutable.close()
        # Retain all original donor tables, including unrecognized modules, as an inert copy.
        (work/"donor.sqlite").replace(new/"donor-retained.sqlite")
        dest.mkdir()
        for file in new.iterdir():
            file.replace(dest/file.name)
    return details


def ensure_project(db,session,world=""):
    rid=key("nebula-local",session,world)
    save(db,rid,"project","",{"title":world or session,"area":"Imported Nebula Local",
         "type":"World" if world else "Project","order":0,"archived":False,"aliases":[world or session]},1 if db.execute(
         "SELECT 1 FROM records WHERE id=?",(rid,)).fetchone() else 0)
    return rid
