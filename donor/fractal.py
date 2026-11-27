"""Nebula Fractal Memory: bounded owner-entered, revisioned records and scoped retrieval."""
import hashlib
import json
import re
import uuid
from datetime import datetime, timezone

KINDS = ("project", "decision", "task", "procedure", "principle", "observation", "question")
STATES = ("reported", "confirmed", "uncertain", "closed", "withdrawn")
ID = re.compile(r"m-[0-9a-f]{32}")
MAX_RECORDS = 500
MAX_TEXT = 1600
MAX_LINKS = 5

class Conflict(ValueError):
    pass

def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()

def words(text):
    return set(re.findall(r"[\w-]{2,}", text.lower())[:300])

class Memory:
    def __init__(self, db):
        self.db = db
        db.executescript("""
        CREATE TABLE IF NOT EXISTS memory_revisions(
          session TEXT NOT NULL, record_id TEXT NOT NULL, revision INTEGER NOT NULL,
          body TEXT NOT NULL, digest TEXT NOT NULL, at TEXT NOT NULL,
          PRIMARY KEY(session,record_id,revision));
        """)

    @staticmethod
    def decode(row):
        return {"id": row["record_id"], "revision": row["revision"],
                "digest": row["digest"], "at": row["at"], **json.loads(row["body"])}

    def latest(self, session, record_id):
        row = self.db.execute(
            "SELECT * FROM memory_revisions WHERE session=? AND record_id=? ORDER BY revision DESC LIMIT 1",
            (session, record_id)).fetchone()
        return self.decode(row) if row else None

    def current(self, session):
        rows = self.db.execute("""
          SELECT r.* FROM memory_revisions r WHERE session=? AND revision=(
            SELECT MAX(revision) FROM memory_revisions s
            WHERE s.session=r.session AND s.record_id=r.record_id)
          ORDER BY at DESC,record_id LIMIT ?
          """, (session, MAX_RECORDS)).fetchall()
        return [self.decode(r) for r in rows]

    def history(self, session, record_id):
        if not isinstance(record_id, str) or not ID.fullmatch(record_id):
            raise ValueError("Invalid memory ID")
        return [self.decode(r) for r in self.db.execute(
            "SELECT * FROM memory_revisions WHERE session=? AND record_id=? ORDER BY revision DESC LIMIT 50",
            (session, record_id))]

    def revise(self, session, data, *, internal_witness=None, after_insert=None):
        if not isinstance(data, dict):
            raise ValueError("Expected memory object")
        kind, state, title, text = (data.get(k) for k in ("kind","state","title","text"))
        if kind not in KINDS or state not in STATES:
            raise ValueError("Invalid kind or state")
        if not isinstance(title, str) or not 0 < len(title.strip()) <= 120:
            raise ValueError("Title must be 1–120 characters")
        if not isinstance(text, str) or not 0 < len(text.strip()) <= MAX_TEXT:
            raise ValueError("Text must be 1–1600 characters")
        links = data.get("links", [])
        if not isinstance(links, list) or len(links)>MAX_LINKS or any(
                not isinstance(x,str) or not ID.fullmatch(x) for x in links):
            raise ValueError("Use up to five local memory IDs")
        links = sorted(set(links))
        record_id = data.get("id")
        expected = data.get("expected", 0)
        if type(expected) is not int or expected < 0:
            raise ValueError("Invalid expected revision")
        if record_id is None:
            record_id = "m-" + uuid.uuid4().hex
            if expected != 0:
                raise Conflict("New records require revision zero")
        elif not isinstance(record_id, str) or not ID.fullmatch(record_id) or expected < 1:
            raise ValueError("Existing record requires ID and revision")
        source = data.get("source", "")
        if not isinstance(source,str) or len(source)>4096:
            raise ValueError("Invalid source")
        # Explicit write transaction serializes concurrent revision checks.
        self.db.execute("BEGIN IMMEDIATE")
        try:
            previous = self.latest(session, record_id)
            if (previous["revision"] if previous else 0) != expected:
                raise Conflict("Record changed or belongs to another session; refresh first")
            if not previous and len(self.current(session)) >= MAX_RECORDS:
                raise ValueError("Workspace memory limit reached")
            if record_id in links or any(not self.latest(session, x) for x in links):
                raise ValueError("Links must name other records in this workspace")
            if internal_witness is not None:
                witness = internal_witness
            elif source:
                row = self.db.execute("SELECT digest FROM documents WHERE session=? AND source=?",
                                      (session,source)).fetchone()
                if not row:
                    raise ValueError("Source not in this workspace")
                witness = {"type":"document","source":source,"sha256":row["digest"]}
            else:
                witness = {"type":"operator","source":"explicit local entry"}
            body = {"kind":kind,"state":state,"title":title.strip(),"text":text.strip(),
                    "links":links,"witness":witness,
                    "previous_digest":previous["digest"] if previous else None,
                    "authority":"operator_record_not_independent_verification"}
            revision = expected + 1
            fingerprint = digest({"session":session,"id":record_id,"revision":revision,"body":body})
            at = datetime.now(timezone.utc).isoformat()
            self.db.execute("INSERT INTO memory_revisions VALUES (?,?,?,?,?,?)",
                (session,record_id,revision,json.dumps(body,ensure_ascii=False),fingerprint,at))
            if after_insert is not None:
                after_insert(record_id)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise
        return self.latest(session,record_id)

    def witness_status(self, session, record):
        witness = record["witness"]
        if witness["type"] == "bridge":
            return "foreign_response_operator_interpretation_unverified"
        if witness["type"] == "operator":
            return "operator_report"
        row = self.db.execute("SELECT digest FROM documents WHERE session=? AND source=?",
                              (session,witness["source"])).fetchone()
        return "snapshot_matches" if row and row["digest"] == witness["sha256"] else "snapshot_changed_or_missing"

    def pack(self, session, query, limit=5):
        # Bounded local graph projection; never automatically traverses another workspace.
        terms = words(query)
        records = {r["id"]:r for r in self.current(session) if r["state"] not in ("withdrawn","closed")}
        ranked = []
        for r in records.values():
            score = len(terms & words(r["title"]+" "+r["text"]))
            if score:
                ranked.append((score,r["id"]))
        ranked.sort(key=lambda p:(-p[0],p[1]))
        chosen = [i for _,i in ranked[:min(limit,3)]]
        # One hop along explicitly recorded relationships, not arbitrary similarity.
        for origin in list(chosen):
            for related in records[origin]["links"]:
                if related in records and related not in chosen and len(chosen)<limit:
                    chosen.append(related)
        selected = []
        for i in chosen[:limit]:
            r = dict(records[i])
            r["witness_status"] = self.witness_status(session,r)
            selected.append(r)
        return {"schema":"nebula.context-pack/v1","session":session,"query":query,
                "admission":"none","records":selected,
                "notice":"Owner-entered memory; confirmed means operator-confirmed, not independently verified."}

    def model_context(self, session, query, budget=2200):
        records, sources = [], []
        for r in self.pack(session,query)["records"]:
            label = "M"+str(len(records)+1)
            item = {"id":label,"memory_id":r["id"],"revision":r["revision"],
                    "kind":r["kind"],"state":r["state"],"title":r["title"],
                    "text":r["text"],"witness_status":r["witness_status"]}
            encoded = json.dumps(item,ensure_ascii=False)
            if len(encoded)>budget:
                continue
            budget -= len(encoded)
            records.append(item)
            sources.append({"id":label,"source":"memory:"+r["id"]+"@"+str(r["revision"]),
                            "sha256":r["digest"],"offset":0})
        return records,sources
