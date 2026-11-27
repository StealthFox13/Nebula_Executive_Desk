"""Task Bridge v1.3 export and dated, account-scoped mirror snapshots."""
import csv
import io
import re
from datetime import date

from store import Conflict, get, key, now, records, save, text

HEADERS = ("Action","List","Task ID","Title","Notes","Due Date","Processing Status",
           "Result","Processed At","Parent Task ID","Destination List","Previous Task ID","Confirmation Token")
COMMANDS = ("CREATE_LIST","CREATE","CREATE_SUBTASK","MOVE_SUBTASK","UNNEST_TASK","UPDATE",
            "COMPLETE","REOPEN","MOVE_TO_LIST","REORDER_TASK","RENAME_LIST","PREVIEW_DELETE","PREVIEW_CLEAR")
FIELDS = ("action","list","task_id","title","body","due",None,None,None,"parent","destination","previous","confirmation")


def date_only(value):
    if value and (not re.fullmatch(r"\d{4}-\d{2}-\d{2}",value) or not date.fromisoformat(value)):
        raise ValueError("Due date must be a real calendar date in YYYY-MM-DD form.")
    return value


def row(data):
    values = [text(data.get(field,""),16000) if field else "" for field in FIELDS]
    action, source_list, task, title, _, due, *_, parent, dest, previous, confirmation = values
    if action not in COMMANDS:
        raise ValueError("Select an enabled Task Bridge action.")
    date_only(due)
    if not source_list.strip():
        raise ValueError("Supply the source list or list ID.")
    if action in {"CREATE","CREATE_SUBTASK","MOVE_TO_LIST","PREVIEW_DELETE"} and not title.strip():
        raise ValueError("Supply the title or expected title.")
    if action not in {"CREATE","CREATE_SUBTASK","CREATE_LIST","RENAME_LIST","PREVIEW_CLEAR"} and not task.strip():
        raise ValueError("Supply an exact target ID or reviewed prior QROW reference.")
    if action in {"CREATE_SUBTASK","MOVE_SUBTASK"} and (not parent or parent == task):
        raise ValueError("Supply a distinct top-level parent ID.")
    if action in {"MOVE_TO_LIST","RENAME_LIST"} and not dest:
        raise ValueError("Supply the destination list or new name.")
    if action == "RENAME_LIST" and source_list.strip().casefold() == "nebula":
        raise ValueError("The default Nebula list is protected.")
    if previous and previous == task:
        raise ValueError("Previous task must differ from the target.")
    suffixes={
        "CREATE": {"L"}, "CREATE_SUBTASK": {"J","L"}, "MOVE_SUBTASK": {"J","L"},
        "UNNEST_TASK": {"L"}, "REORDER_TASK": {"L"}, "MOVE_TO_LIST": {"K"},
        "RENAME_LIST": {"K"}, "PREVIEW_DELETE": {"M"}, "PREVIEW_CLEAR": {"M"},
    }
    extra={column for column,value in zip(("J","K","L","M"),(parent,dest,previous,confirmation)) if value}
    if extra - suffixes.get(action,set()):
        raise ValueError("This action does not accept " + ", ".join(sorted(extra-suffixes.get(action,set()))) + ".")
    if action=="PREVIEW_CLEAR" and task:
        raise ValueError("PREVIEW_CLEAR applies to the list. Leave column C blank.")
    if action=="UPDATE" and not any((title,values[4],due)):
        raise ValueError("UPDATE requires a title, notes or due date.")
    for value in (task,parent,previous):
        if value.upper().startswith("QROW:") and not re.fullmatch(r"QROW:[2-9]|QROW:[1-9]\d+",value,re.I):
            raise ValueError("Use a valid prior sheet row when supplying QROW.")
    return values


def safe_cell(value, tsv):
    if tsv:
        value = re.sub(r"[\t\r\n]+"," ",value)
    if value.lstrip().startswith(("=","+","-","@")) or value.startswith(("\t","\r","\n")):
        value = "'" + value
    return value


def export(rows, delimiter):
    out = io.StringIO(newline="")
    writer = csv.writer(out,delimiter=delimiter,lineterminator="\r\n")
    for data in rows:
        writer.writerow([safe_cell(cell,delimiter=="\t") for cell in row(data)])
    return out.getvalue()


def queue_input(raw, delimiter):
    reader = csv.reader(io.StringIO(raw,newline=""),delimiter=delimiter)
    result = []
    for index, cells in enumerate(reader):
        if not cells:
            continue
        if index == 0 and cells[0] == "Action":
            continue
        if len(cells) not in {10,13}:
            raise ValueError("Queue rows must have exactly 10 legacy or 13 current columns.")
        if any(cells[6:9]):
            raise ValueError("Processed/pending queue output fields are present. Reconcile the live row separately.")
        result.append({f:v for f,v in zip(FIELDS,cells) if f})
    return result


def mirror_input(raw, delimiter, account, scope):
    account = text(account,120,True)
    reader = csv.DictReader(io.StringIO(raw,newline=""),delimiter=delimiter)
    required = {"List","Task ID","Title","Notes","Due Date","Status","List ID"}
    if not reader.fieldnames or not required <= set(reader.fieldnames):
        raise ValueError("Use the Tasks Mirror header row, including List ID.")
    packets = []
    for item in reader:
        if not any(item.get(f) for f in required):
            continue
        list_id = text(item["List ID"],160,True)
        task_id = text(item["Task ID"],160,True)
        data = {"title":text(item["Title"],300,True),"body":item["Notes"],"list":item["List"],
                "due":date_only((item["Due Date"] or "")[:10]),"external_status":item["Status"],
                "account":account,"list_id":list_id,"task_id":task_id,"source":"Google Tasks mirror",
                "source_updated":item.get("Updated") or "","completed_at":item.get("Completed") or "",
                "parent":item.get("Parent Task ID") or "","position":item.get("Position") or "",
                "url":item.get("Web View Link") or ""}
        rid = key("Google Tasks",account,list_id,task_id)
        packets.append((rid,"task",scope,data))
    return packets


def review(db, request):
    record = get(db,request.get("id"))
    if not record or record["kind"] not in {"draft","handoff"}:
        raise ValueError("Choose a draft or handoff.")
    if request.get("revision") != record["revision"]:
        raise Conflict("Draft changed before review.")
    data = record["data"]
    if record["kind"] == "draft":
        row(data)
    elif not data.get("body","").strip():
        raise ValueError("Write a handoff before reviewing.")
    return {"record":save(db,record["id"],record["kind"],record["scope"],
                          {**data,"reviewed":True,"reviewed_at":now()},record["revision"])}


def planning(db, scope=None):
    rows = records(db,scope)
    overrides = {r["data"]["task_id"]:r["data"] for r in rows
                 if r["kind"]=="planning" and r["data"].get("task_id")}
    results = []
    for item in rows:
        data = item["data"]
        if item["kind"] == "task":
            inferred = re.match(r"^\s*\[?(P[1-5])\b",data.get("body",""),re.I)
            priority = data.get("priority") or (inferred[1].upper() if inferred else "")
            plan = overrides.get(item["id"],{})
            results.append({**item,"effective_priority":plan.get("priority",priority),
                            "effective_lane": plan.get("lane","Ready")})
        elif item["kind"]=="planning" and not data.get("task_id"):
            results.append({**item,"effective_priority":data.get("priority",""),
                            "effective_lane":data.get("lane","Ready")})
    return sorted(results,key=lambda r:(int(p[1]) if (p := r["effective_priority"]) in {"P1","P2","P3","P4","P5"} else 6,
                                        r["data"].get("due") or "9999",r["data"]["title"].casefold()))


def pick_reviewed(db, ids, kind):
    if not isinstance(ids,list) or not ids or len(ids)>500 or len(set(ids))!=len(ids):
        raise ValueError("Select one or more distinct reviewed records.")
    selected = [get(db,rid) for rid in ids]
    if any(not r or r["kind"]!=kind or not r["data"].get("reviewed") for r in selected):
        raise ValueError("Review every selected record before export.")
    return [r["data"] for r in selected]
