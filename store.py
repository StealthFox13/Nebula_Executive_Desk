"""Local repository and atomic mutation/receipt boundary."""
import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import NAMESPACE_URL, uuid4, uuid5

SCHEMA = 2
ROOT = Path(__file__).resolve().parent
KINDS = {"project", "note", "continuity", "document", "source", "topic", "qrg",
         "task", "planning", "draft", "handoff", "message", "protocol", "archive"}
PRIORITIES = {"", "P1", "P2", "P3", "P4", "P5"}
LANES = {"Ready", "Waiting", "Blocked"}
TBP_ID = "tbp-master-002"
TBP = {"title": "Third Brain Protocol master", "version": "2.0.0-rc.1",
       "status": "review_candidate",
       "url": ""}


class Conflict(ValueError):
    pass


def now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def pack(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def key(*values):
    return str(uuid5(NAMESPACE_URL, "bladed-bolt:" + pack(values)))


def text(value, limit=4000, required=False):
    if not isinstance(value, str) or len(value) > limit or (required and not value.strip()):
        raise ValueError(f"Expected {'nonempty ' if required else ''}text up to {limit} characters.")
    return value


def connect(root, *, initialize=False):
    path = Path(root) / "desk.sqlite3"
    if not initialize and not path.is_file():
        raise ValueError("Data directory has no desk database.")
    db = sqlite3.connect(path, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA trusted_schema=OFF")
    return db


@contextmanager
def opened(root):
    db = connect(root)
    try:
        yield db
    finally:
        db.close()


@contextmanager
def atomic(db):
    db.execute("BEGIN IMMEDIATE")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def initialize(root):
    root = Path(root)
    if not root.anchor or not Path(root.anchor).exists():
        raise ValueError("The configured data drive is unavailable. Choose an existing drive.")
    root.mkdir(parents=True, exist_ok=True)
    db = connect(root, initialize=True)
    try:
        db.execute("PRAGMA journal_mode=WAL")
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version == 0:
            existing = db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchone()
            if existing:
                raise ValueError("Unknown database layout. Start with a new data directory.")
            # SQLite makes the schema and the version visible together.
            db.executescript("BEGIN IMMEDIATE;\n" + (ROOT / "migrations/001.sql").read_text(encoding="utf-8") + "\n" + (ROOT / "migrations/002.sql").read_text(encoding="utf-8") + "\nCOMMIT;")
        elif version != SCHEMA:
            raise ValueError(f"Schema {version} requires an explicit copy-based upgrade.")
        with atomic(db):
            if not get(db, TBP_ID):
                save(db, TBP_ID, "protocol", "", TBP, 0)
    finally:
        db.close()


def as_record(row):
    return {**dict(row), "data": json.loads(row["data"])} if row else None


def get(db, rid):
    return as_record(db.execute("SELECT * FROM records WHERE id=?", (rid,)).fetchone())


def records(db, scope=None, kind=None):
    return [as_record(row) for row in db.execute(
        "SELECT * FROM records WHERE (? IS NULL OR scope=?) AND (? IS NULL OR kind=?) ORDER BY updated DESC,rowid DESC",
        (scope, scope, kind, kind))]


def save(db, rid, kind, scope, data, expected):
    current = get(db, rid)
    revision = current["revision"] if current else 0
    if not isinstance(expected, int) or expected != revision:
        raise Conflict("Record changed since it was opened. Reload before saving.")
    if kind not in KINDS or (current and current["kind"] != kind):
        raise ValueError("Record kind is invalid or immutable.")
    if current and (current["data"], current["scope"]) == (data, scope):
        return current
    if scope:
        project = get(db, scope)
        if not project or project["kind"] != "project":
            raise ValueError("Select an existing project or world.")
    at = now()
    encoded = pack(data)
    args = (rid, kind, scope, revision + 1, encoded, current["created"] if current else at, at)
    db.execute("""INSERT INTO records VALUES (?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET scope=excluded.scope, revision=excluded.revision,
        data=excluded.data, updated=excluded.updated""", args)
    db.execute("INSERT INTO revisions VALUES(?,?,?,?)", (rid, revision + 1, pack({"scope":scope,"data":data}), at))
    return get(db, rid)


def write(db, action, payload, handler):
    op = text(payload.get("op"), 100, True)
    fingerprint = sha(pack([action, {k:v for k,v in payload.items() if k != "op"}]).encode())
    with atomic(db):
        row = db.execute("SELECT * FROM receipts WHERE op=?", (op,)).fetchone()
        if row:
            if row["fingerprint"] != fingerprint:
                raise Conflict("This operation ID belongs to a different request.")
            return json.loads(row["result"])
        result = handler()
        result["receipt"] = {"operation_id":op, "action":action, "at":now(),
                             "local_status":result.get("status", "saved"), "provider_status":"not_submitted"}
        db.execute("INSERT INTO receipts VALUES (?,?,?,?,?)",
                   (op, action, fingerprint, pack(result), result["receipt"]["at"]))
        return result


def receipt_list(db, query=""):
    return [item for row in db.execute("SELECT result FROM receipts ORDER BY rowid DESC LIMIT 1000")
            if query.casefold() in pack(item := json.loads(row[0])["receipt"]).casefold()]


def edit(db, request):
    rid = text(request.get("id") or str(uuid4()), 160, True)
    scope = text(request.get("scope", ""), 160)
    kind = request.get("kind")
    data = request.get("data")
    if not isinstance(data, dict) or kind not in {"project","note","continuity","document","topic","qrg","planning","draft","handoff","protocol"}:
        raise ValueError("Choose an editable record kind.")
    current = get(db, rid)
    data = {**(current["data"] if current else {}), **data}
    text(data.get("title"), 240, True)
    for field in ("body","url","source","book","page","question","paper_status","next_session","notebook","notes_ref","estimate"):
        if field in data:
            text(data[field], 128_000 if field == "body" else 3000)
    if kind == "project":
        from math import isfinite
        order = data.get("order", 0)
        if (data.get("type") not in {"Project","World"} or not isinstance(order,(int,float))
                or not isfinite(order) or not isinstance(data.get("archived",False),bool)):
            raise ValueError("Choose a valid project type, order and archive state.")
        prior = current["data"] if current else {}
        aliases = prior.get("aliases", [])
        if prior.get("title") and prior["title"] != data["title"] and prior["title"] not in aliases:
            aliases = [*aliases, prior["title"]]
        data["aliases"] = aliases
        scope = ""
    if kind == "protocol":
        if rid != TBP_ID or not data.get("url","").startswith("https://"):
            raise ValueError("Provide an HTTPS reference URL.")
        data = {**TBP, "url":data["url"], "version":text(data.get("version"),120,True)}
        scope = ""
    if kind == "planning":
        if data.get("priority","") not in PRIORITIES or data.get("lane","Ready") not in LANES:
            raise ValueError("Choose a valid priority and execution lane.")
        if task_id := data.get("task_id"):
            task = get(db, task_id)
            if not task or task["kind"] != "task" or task["scope"] != scope or rid != key("planning",task_id):
                raise ValueError("Planning override does not match the selected task.")
        data["priority_source"] = "owner"
    if kind in {"draft","handoff"}:
        data["reviewed"] = False  # every edit requires renewed review
    return {"record":save(db,rid,kind,scope,data,request.get("revision",0))}


def manual_import(db, request):
    scope = text(request.get("scope",""),160)
    name = text(request.get("name"),160,True)
    if any(c in name for c in "/\\:") or any(ord(c)<32 for c in name) or Path(name).suffix.lower() not in {".txt",".md"}:
        raise ValueError("Choose a plain .txt or .md filename.")
    import base64
    raw = base64.b64decode(text(request.get("encoded"),180000), validate=True)
    if not raw or len(raw) > 131072:
        raise ValueError("File must be between 1 byte and 128 KiB.")
    body = raw.decode("utf-8-sig")
    digest = sha(raw)
    rid = key("manual",scope,name)
    current = get(db,rid)
    seen = db.execute("SELECT revision FROM source_versions WHERE id=? AND digest=?",(rid,digest)).fetchone()
    if seen:
        return {"status":"duplicate_snapshot","record":current,"matching_revision":seen[0]}
    result = save(db,rid,"source",scope,{"title":name,"body":body,"sha256":digest,"provider":"manual",
                 "freshness":"imported_snapshot","cached_at":now()}, current["revision"] if current else 0)
    db.execute("INSERT INTO source_versions VALUES(?,?,?)",(rid,digest,result["revision"]))
    return {"record":result}
