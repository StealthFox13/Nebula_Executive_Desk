"""Copy-based import preview. Apply an explicit, revision-checked row selection."""
import json
import math
from datetime import datetime, timedelta, timezone

from clock import milliseconds, view
from store import get, key, now, pack, save, sha, text
from tasks import mirror_input, queue_input

ALIASES = {"personal":"Personal & life","willow":"Willow Life Services","bolt":"Team Bolt",
           "ai":"AI & Nebula","knowledge":"Knowledge"}
HOSTED = {"note":"note","document":"document","knowledge":"topic","projectstate":"continuity",
          "planning":"planning","time":"archive","taskdraft":"draft","tasksnapshot":"task","settings":"archive"}


def utc(value):
    value = datetime.fromisoformat(value.replace("Z","+00:00"))
    if value.tzinfo is None:
        raise ValueError("Legacy timestamps must include UTC or an explicit offset.")
    return value.astimezone(timezone.utc).isoformat(timespec="milliseconds")


def clock_payload(data):
    start = utc(data.get("startedAt") or data.get("started"))
    raw_end = data.get("endedAt") or data.get("ended")
    is_managed = data.get("clockType") == "willow_office"
    end = utc(raw_end) if raw_end else None
    if not end:
        raise ValueError("Open or undated legacy time requires manual review.")
    elapsed = milliseconds(start,end)
    breaks = data.get("breaks",[])
    converted = []
    prior = start
    for entry in sorted(breaks,key=lambda b:b.get("startedAt") or b.get("start") or ""):
        begin = utc(entry.get("startedAt") or entry.get("start"))
        finish = utc(entry.get("endedAt") or entry.get("end"))
        if not prior <= begin <= finish <= end:
            raise ValueError("Legacy breaks overlap or fall outside the recorded session.")
        converted.append({"id":entry.get("id"),"start":begin,"end":finish})
        prior = finish
    pause = sum(milliseconds(b["start"],b["end"]) for b in converted)
    net = data.get("minutes")
    manual = data.get("additionalAwayMinutes", data.get("offlineMinutes",0))
    if type(manual) not in (int,float) or not math.isfinite(manual) or manual < 0:
        raise ValueError("Invalid original deduction.")
    if net is not None:
        if type(net) not in (int,float) or not math.isfinite(net) or net < 0:
            raise ValueError("Invalid original net time.")
        # Donor minutes are already net. Recover the effective deduction from that total.
        seconds = round((elapsed-pause)/1000-net*60)
        if seconds < 0 or abs(seconds-round(manual*60))>60:
            raise ValueError("Legacy elapsed, deduction and net totals need manual reconciliation.")
    else:
        seconds = round(manual*60)
    if elapsed-pause < seconds*1000:
        raise ValueError("Legacy deduction exceeds available work.")
    return {"start":start,"end":end,"breaks":converted,"manual_seconds":seconds,
            "notes":data.get("notes") or data.get("body") or "",
            "clock_type":"willow_office" if is_managed else "legacy_manual"}


def hosted_packets(payload, scope, account):
    entries = payload.get("records")
    if payload.get("version") != 1 or not isinstance(entries,list):
        raise ValueError("Choose a hosted version 1 records envelope.")
    projects = {}
    output = []
    for row in entries:
        payload = row["payload"]
        label = row.get("project","")
        mapped = key("hosted-project",label) if label else scope
        if label:
            projects[mapped] = ("project","",{"title":ALIASES.get(label,label),"type":"Project","area":ALIASES.get(label,""),
                                              "order":0,"archived":False,"aliases":[label]})
        kind = HOSTED.get(row.get("kind"),"archive")
        rid = row.get("id") or key("hosted-content",row)
        rid = text(rid,160,True)
        data = {**payload,"title":payload.get("title") or f"Imported {row.get('kind','record')}",
                "original_kind":row.get("kind"),"origin":"hosted_hub","source_record_id":row.get("id"),
                "source_created":row.get("created"),"source_updated":row.get("updated")}
        if row.get("kind") == "time":
            try:
                data["legacy_clock"] = clock_payload(payload)
            except (ValueError, TypeError, AttributeError, KeyError) as error:
                data["migration_warning"] = str(error)
        if kind == "task":
            account = text(account,120,True)
            data.update(account=account, list_id=text(payload.get("listId"),160,True),
                        task_id=text(payload.get("taskId"),160,True),
                        external_status=payload.get("status",""),due=payload.get("due",""),
                        url=payload.get("webViewLink") or payload.get("url",""))
            data["body"] = payload.get("body") or payload.get("notes") or ""
            rid = key("Google Tasks",account,data["list_id"],data["task_id"])
        if kind == "planning" and payload.get("taskId") and payload.get("listId"):
            if not account:
                raise ValueError("Supply the original Google account label to link task planning.")
            task_id = key("Google Tasks",account,payload["listId"],payload["taskId"])
            rid = key("planning",task_id)
            data.update(task_id=task_id,priority=payload.get("priority",""),
                        lane=str(payload.get("lane") or payload.get("executionState") or "Ready").capitalize(),
                        priority_source=payload.get("prioritySource","imported"))
        if kind == "draft":
            data.update(action=payload.get("command") or payload.get("action",""),
                        task_id=payload.get("taskId",""),parent=payload.get("parentTaskId",""),
                        destination=payload.get("destinationList",""),previous=payload.get("previousTaskId",""),
                        confirmation=payload.get("confirmationToken",""),reviewed=False)
        output.append((rid,kind,mapped,data))
    return [(rid,*values) for rid,values in projects.items()] + output


def navigator_packets(payload, scope):
    if payload.get("format") != "noera-navigator-backup" or payload.get("schemaVersion") != 3:
        raise ValueError("Choose a Noera Navigator version 3 workspace backup JSON.")
    workspace = payload["workspace"]
    if workspace.get("workspaceId") != "noera-archivist-private":
        raise ValueError("Unexpected Navigator workspace ID.")
    output = []
    topic_collection = workspace.get("knowledgeTopics",{})
    for id, value in topic_collection.items():
        paper = value.get("paper") or {}
        output.append((key("navigator-topic",id),"topic",scope,
            {**value,"title":value.get("title") or id,"body":value.get("goal",""),
             "question":value.get("questions",""),"next_session":value.get("next",""),
             "book":paper.get("book",""),"page":paper.get("pages",""),"paper_status":paper.get("stage","not_started"),
             "source_record_id":id,"origin":"navigator"}))
    for id, value in workspace.get("knowledgeRecords",{}).items():
        parent = value.get("topic")
        output.append((key("navigator-note",id),"note",scope,{**value,"title":value.get("title") or id,
            "body":value.get("original") or value.get("summary",""),"source":value.get("sourceRef",""),
            "topic_id":key("navigator-topic",parent) if parent in topic_collection else "",
            "link_warning":"Missing original topic: " + str(parent) if parent and parent not in topic_collection else "",
            "source_record_id":id,"origin":"navigator"}))
    return output


def preview(db, request):
    source = text(request.get("source"),40,True)
    raw = text(request.get("raw"),12_500_000,True)
    scope = text(request.get("scope",""),160)
    account = text(request.get("account",""),120)
    separator = "\t" if request.get("delimiter")=="tsv" else ","
    if source == "mirror":
        candidates = mirror_input(raw,separator,account,scope)
    elif source == "queue":
        candidates = [(key("queue",scope,data),"draft",scope,{**data,"reviewed":False})
                      for data in queue_input(raw,separator)]
    elif source == "hosted":
        candidates = hosted_packets(json.loads(raw),scope,account)
    elif source == "navigator":
        candidates = navigator_packets(json.loads(raw),scope)
    else:
        raise ValueError("Unknown migration input format.")
    if len(candidates)>1500:
        raise ValueError("Preview at most 1,500 records per batch.")
    digest = sha(pack([source,candidates]).encode())
    result = []
    seen = set()
    for rid,kind,project,data in candidates:
        current = get(db,rid)
        decision = "create" if not current else "update"
        warning = data.get("migration_warning") or data.get("link_warning") or ""
        if rid in seen or (current and current["kind"] != kind):
            decision, warning = "reject", "Duplicate ID within packet or kind conflict."
        elif current and kind=="project":
            decision = "skip"  # existing owner-managed layout must survive replays
        elif current and current["scope"]==project and current["data"]==data:
            decision = "skip"
        elif current and kind=="task" and (current["data"].get("source_updated") or "") > data.get("source_updated",""):
            decision, warning = "reject", "Snapshot is older than the existing task source."
        elif current and kind=="planning" and current["data"].get("priority_source")=="owner":
            decision,warning = "skip","Owner planning override retained."
        result.append({"id":rid,"kind":kind,"scope":project,"data":data,
                       "revision":current["revision"] if current else 0,"before":current["data"] if current else None,
                       "decision":decision,"warning":warning})
        seen.add(rid)
    token = key("preview",digest,[(r["id"],r["revision"]) for r in result])
    db.execute("INSERT OR IGNORE INTO imports VALUES (?,?,?,?)",(token,source,pack(result),now()))
    return {"preview_id":token,"digest":digest,"rows":result}


def apply(db, request):
    key_value = text(request.get("preview_id"),120,True)
    staged = db.execute("SELECT plan FROM imports WHERE digest=?",(key_value,)).fetchone()
    if not staged:
        raise ValueError("Open a migration preview first.")
    selectors = request.get("selected")
    if not isinstance(selectors,list) or not selectors or len(selectors)>1500 or any(type(x)!=int for x in selectors):
        raise ValueError("Select reviewed rows before importing.")
    rows = json.loads(staged[0])
    outcomes = []
    for index in sorted(set(selectors)):
        if not 0 <= index < len(rows):
            raise ValueError("Invalid preview selection.")
        item = rows[index]
        rid = item["id"]
        current = get(db,rid)
        db.execute("SAVEPOINT import_item")
        try:
            decision = item["decision"]
            if decision in {"reject","skip"}:
                outcome = decision
            elif current and (current["data"],current["scope"])==(item["data"],item["scope"]):
                outcome = "skip"
            else:
                save(db,rid,item["kind"],item["scope"],item["data"],item["revision"])
                clock = item["data"].get("legacy_clock")
                if clock and clock["clock_type"] == "willow_office":
                    session = key("hosted-clock",rid)
                    known = db.execute("SELECT 1 FROM clock_sessions WHERE id=?",(session,)).fetchone()
                    if not known:
                        db.execute("INSERT INTO clock_sessions VALUES(?,?,?,1,?,?)",
                                   (session,clock["start"],clock["end"],clock["notes"],clock["manual_seconds"]))
                        for offset, entry in enumerate(clock["breaks"]):
                            db.execute("INSERT INTO clock_breaks VALUES(?,?,?,?)",
                                       (key("hosted-break",session,entry["id"] or offset), session,entry["start"],entry["end"]))
                        db.execute("INSERT INTO clock_history VALUES(?,1,?)",(session,pack(view(db,session))))
                outcome = decision
            outcomes.append({"id":rid,"outcome":outcome,"warning":item["warning"]})
        except (ValueError, TypeError) as error:
            db.execute("ROLLBACK TO import_item")
            outcomes.append({"id":rid,"outcome":"rejected","warning":str(error)})
        finally:
            db.execute("RELEASE import_item")
    return {"outcomes":outcomes}
