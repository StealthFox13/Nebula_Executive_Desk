"""Durable Willow office clock. UTC elapsed time and integer milliseconds."""
from datetime import datetime
from decimal import Decimal
from uuid import uuid4

from store import Conflict, now, pack, text


def milliseconds(start, end):
    delta = datetime.fromisoformat(end) - datetime.fromisoformat(start)
    return (delta.days * 86400 + delta.seconds) * 1000 + delta.microseconds // 1000


def view(db, rid, at=None):
    row = db.execute("SELECT * FROM clock_sessions WHERE id=?", (rid,)).fetchone()
    if not row:
        return None
    data = dict(row)
    endpoint = data["end"] or at or now()
    breaks = [dict(r) for r in db.execute("SELECT * FROM clock_breaks WHERE session=? ORDER BY start,id",(rid,))]
    elapsed = milliseconds(data["start"],endpoint)
    paused = sum(milliseconds(b["start"],b["end"] or endpoint) for b in breaks)
    net = max(0, elapsed - paused - data["manual_seconds"] * 1000)
    return {**data, "breaks":breaks,"gross_ms":elapsed,"break_ms":paused,"net_ms":net,
            "value_numerator":net*45,"value_denominator":3600000,
            "state":"Clocked out" if data["end"] else "On break" if any(not b["end"] for b in breaks) else "Working"}


def active(db):
    row = db.execute("SELECT id FROM clock_sessions WHERE end IS NULL").fetchone()
    return view(db,row[0]) if row else None


def history(db):
    return [view(db,row[0]) for row in db.execute("SELECT id FROM clock_sessions ORDER BY start DESC,id LIMIT 500")]


def transition(db, request, at=None):
    at = at or now()
    verb = request.get("verb")
    if verb not in {"in","break","resume","out","edit"}:
        raise ValueError("Unknown clock action.")
    current = active(db)
    if verb == "in":
        if current:
            raise Conflict("An office session is already active.")
        rid = str(uuid4())
        db.execute("INSERT INTO clock_sessions(id,start,revision,notes) VALUES(?,?,1,?)",
                   (rid, at, text(request.get("notes",""),12000)))
    else:
        rid = text(request.get("id"),160,True)
        session = view(db,rid,at)
        if not session or request.get("revision") != session["revision"]:
            raise Conflict("The office session changed. Reload and try again.")
        if verb != "edit" and session["end"]:
            raise Conflict("This session is already closed.")
        open_break = next((b for b in session["breaks"] if b["end"] is None),None)
        last = session["breaks"][-1] if session["breaks"] else None
        lower = (last["end"] or last["start"]) if last else session["start"]
        if verb != "edit" and milliseconds(lower,at) < 0:
            raise ValueError("System time predates the last transition. Check the Windows clock.")
        if verb == "break":
            if open_break:
                raise Conflict("A break is already open.")
            db.execute("INSERT INTO clock_breaks VALUES (?,?,?,NULL)",(str(uuid4()),rid,at))
        if verb in {"resume","out"}:
            if verb == "resume" and not open_break:
                raise Conflict("There is no break to resume from.")
            if open_break:
                db.execute("UPDATE clock_breaks SET end=? WHERE id=?",(at,open_break["id"]))
        if verb == "out":
            db.execute("UPDATE clock_sessions SET end=? WHERE id=?",(at,rid))
        notes = text(request.get("notes",session["notes"]),12000)
        updated = view(db,rid,at)
        minutes = request.get("minutes", str(Decimal(session["manual_seconds"])/60))
        try:
            seconds = Decimal(str(minutes))*60
            if not seconds.is_finite() or seconds < 0 or seconds > 31536000:
                raise ValueError()
            seconds = round(seconds)
        except (ArithmeticError, ValueError):
            raise ValueError("Enter nonnegative additional non-working minutes.") from None
        if seconds*1000 > updated["gross_ms"]-updated["break_ms"]:
            raise ValueError("Extra deduction exceeds available elapsed work. Exclude recorded breaks.")
        db.execute("UPDATE clock_sessions SET revision=revision+1, notes=?, manual_seconds=? WHERE id=?",
                   (notes,seconds,rid))
    result = view(db,rid,at)
    db.execute("INSERT INTO clock_history VALUES(?,?,?)",(rid,result["revision"],pack(result)))
    return {"session":result}
