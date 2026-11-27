"""Windows-friendly local application entrypoint and guarded HTTP API."""
import argparse
import contextlib
import json
import mimetypes
import os
import re
import secrets
import shutil
import sqlite3
import sys
import uuid
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import clock
import migration
import model
import recovery
import tasks
from donor import dream, fractal, librarian, owner_identity, storyship, studio
from drive_worker import Worker
from donor_unit import NestedTransactions
from store import (ROOT, Conflict, atomic, edit, get, initialize, key, manual_import, now,
                   opened, pack, receipt_list, records, save, sha, text, write)

VERSION="1.0.0"
STATIC={"/": "index.html", "/desk.css":"desk.css", "/desk.js":"desk.js",
        "/priority.mjs":"priority.mjs", "/guides.json":"guides.json", "/pages.js":"pages.js", "/ui.js":"ui.js", "/chat.js":"chat.js"}
MAX_BODY=18_000_000
CSP=("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
     "connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
CREATIVE={
    "story":(storyship,{"list","history","lookout","packet","save"}),
    "studio":(studio,{"board","preview","get_preview","plan","load_plan","return","accidents"}),
    "dream":(dream,{"start","list","inspect","propose","review","return"}),
    "librarian":(librarian,{"stage","search","review"}),
}


def load_config(path, root=None):
    path=Path(path).resolve() if path else ROOT/"config.json"
    base=json.loads((ROOT/"config.example.json").read_text(encoding="utf-8"))
    base["data_root"]=str(Path(os.environ.get("LOCALAPPDATA",str(Path.home())))/"BladedBoltLocal"/"data")
    if path.exists():
        supplied=json.loads(path.read_text(encoding="utf-8-sig"))
        base.update(supplied)
    elif path != ROOT/"config.json":
        raise ValueError("The specified config file does not exist.")
    data=Path(root or base["data_root"]).expanduser()
    base["data_root"]=str((path.parent/data).resolve())
    for port in (base.get("port"),base.get("ollama",{}).get("port",11434)):
        if type(port)!=int or not 0<=port<=65535:
            raise ValueError("TCP ports must be integers from 0 to 65535.")
    drive=base.get("drive",{})
    if not isinstance(drive,dict) or not isinstance(drive.get("accounts",[]),list):
        raise ValueError("Invalid Drive configuration.")
    accounts=drive.get("accounts",[])
    labels=[]
    for account in accounts:
        label=text(account.get("label"),120,True)
        labels.append(label)
        if not re.fullmatch(r"[A-Za-z0-9_.-]{10,190}\.apps\.googleusercontent\.com",account.get("client_id","")):
            raise ValueError("Use an installed Desktop OAuth client ID in Drive settings.")
    if len(labels)!=len(set(labels)):
        raise ValueError("Drive account labels must be distinct.")
    return base


def navigator_file(config):
    value=config.get("navigator",{})
    if not value.get("allowed_root"):
        raise ValueError("Navigator folder is not configured.")
    root=Path(value["allowed_root"]).expanduser()
    name=value.get("entry_file","Noera Project Navigator.html")
    entry=Path(name)
    if not root.is_absolute() or not name or entry.is_absolute() or entry.drive or ":" in name or ".." in entry.parts:
        raise ValueError("Navigator needs an absolute approved folder and relative entry file.")
    try:
        approved=root.resolve(strict=True)
        chosen=(approved/entry).resolve(strict=True)
    except OSError:
        raise ValueError("The configured Navigator directory or entry file is unavailable.") from None
    if not root.is_dir() or not chosen.is_relative_to(approved) or not chosen.is_file() or chosen.suffix.lower()!=".html":
        raise ValueError("The Navigator entry must resolve to an HTML file inside the approved folder.")
    return chosen


def donor_keys(db,scope):
    row=db.execute("SELECT value FROM local_settings WHERE key=?",("donor:"+scope,)).fetchone()
    return json.loads(row[0]) if row else {"session":scope or "shared","world":scope}


def donor_action(db,action,data):
    scope=text(data.get("scope",""),160)
    project=get(db,scope) if scope else None
    keys=donor_keys(db,scope)
    session=keys["session"]
    if action=="memory":
        session=scope if keys["world"] else session
        mem=fractal.Memory(db)
        operation=data.get("verb")
        if operation=="list":
            return {"records":mem.current(session)}
        if operation=="history":
            return {"records":mem.history(session,data.get("id"))}
        if operation=="save":
            value=data.get("record") or {}
            source=value.pop("source_id","")
            witness=None
            if source:
                source_ref=model.context(db,scope,[source])[0]
                witness={"type":"document","source":source_ref["title"],"id":source,
                         "sha256":source_ref["sha256"],"revision":source_ref["revision"]}
            return donor_save(db,action,data,lambda cb:mem.revise(session,value,internal_witness=witness,after_insert=cb),
                              lambda rid:mem.latest(session,rid))
        raise ValueError("Unknown memory action.")
    if not project or project["kind"]!="project" or project["data"].get("type")!="World":
        raise ValueError("Choose a World to open its creative modules.")
    module, allowed=CREATIVE[action]
    verb=data.get("verb")
    if verb not in allowed:
        raise ValueError("Creative action is not available.")
    args={**(data.get("arguments") or {}),"world":keys["world"] or scope}
    if action=="story" and verb=="save":
        if args.get("record",{}).get("state")=="canon" and data.get("author_approve") is not True:
            raise ValueError("Canon needs explicit author approval.")
        return donor_save(db,action,data,
            lambda cb:storyship.save(db,session,args["world"],args["record"],after_insert=cb),
            lambda rid:storyship.latest(db,session,args["world"],rid))
    if verb in {"list","inspect","board","get_preview","load_plan","history","lookout","packet","search"}:
        return module.dispatch(db,session,verb,args)
    return write(db,"creative_"+action,data,lambda:{"result":module.dispatch(NestedTransactions(db),session,verb,args)})


def donor_save(db,action,data,operation,lookup):
    op=text(data.get("op"),100,True)
    fingerprint=sha(pack([action,{k:v for k,v in data.items() if k!="op"}]).encode())
    def prior():
        return db.execute("SELECT fingerprint,result FROM receipts WHERE op=?",(op,)).fetchone()
    def remember(rid):
        if prior():
            raise Conflict("Operation already committed. Reload its result.")
        receipt={"operation_id":op,"action":action,"at":now(),"local_status":"saved","provider_status":"not_submitted"}
        result={"record":lookup(rid),"receipt":receipt}
        db.execute("INSERT INTO receipts VALUES(?,?,?,?,?)",(op,action,fingerprint,pack(result),receipt["at"]))
    row=prior()
    if row:
        if row["fingerprint"]!=fingerprint:
            raise Conflict("Operation ID collision.")
        return json.loads(row["result"])
    operation(remember)
    return json.loads(prior()["result"])


def admit(db,data):
    policy=text(data.get("policy"),3000,True)
    if len(policy.encode())>3000 or data.get("approved") is not True:
        raise ValueError("Explicit approval and a working policy of at most 3,000 UTF-8 bytes are required.")
    prior=db.execute("SELECT value FROM local_settings WHERE key='active_identity'").fetchone()
    if prior and data.get("replace") is not True:
        raise Conflict("Active owner policy already exists. Review and explicitly replace it.")
    source=text(data.get("source"),12000,True)
    if prior:
        history=db.execute("SELECT value FROM local_settings WHERE key='identity_history'").fetchone()
        entries=json.loads(history[0]) if history else []
        db.execute("INSERT OR REPLACE INTO local_settings VALUES('identity_history',?)",(pack([*entries,json.loads(prior[0])]),))
    bundle={"schema":"nebula.owner-identity/v1","source":source,"policy":policy,"source_sha256":owner_identity.sha(source),
            "policy_sha256":owner_identity.sha(policy),"imported_at":now()}
    db.execute("INSERT OR REPLACE INTO local_settings VALUES('active_identity',?)",(pack(bundle),))
    return {"policy_sha256":bundle["policy_sha256"]}


def state(db,scope):
    collection=[model.live_freshness(db,r) for r in records(db,scope)]
    identity=db.execute("SELECT value FROM local_settings WHERE key='active_identity'").fetchone()
    return {"projects":records(db,kind="project"),"records":collection,"tasks":tasks.planning(db,scope),
            "clock":clock.active(db),"clock_history":clock.history(db),"latest_receipt":next(iter(receipt_list(db)),None),
            "protocol":get(db,"tbp-master-002"),"identity":"owner_admitted" if identity else "provisional",
            "version":VERSION}


class Desk(ThreadingHTTPServer):
    daemon_threads=True

    def __init__(self,config,*, opener=webbrowser.open, jobs_factory=model.Jobs):
        self.config=config
        self.root=config["data_root"]
        self.bind_fallback=False
        try:
            super().__init__(("127.0.0.1",config["port"]),Handler)
        except OSError as exc:
            if getattr(exc,"winerror",None) not in {10048,10013} and exc.errno not in {48,98}:
                raise
            self.bind_fallback=True
            super().__init__(("127.0.0.1",0),Handler)
        self.origin=f"http://127.0.0.1:{self.server_port}"
        self.token=secrets.token_urlsafe(32)
        self.opener=opener
        self.jobs=jobs_factory(self.root,config.get("ollama",{}))
        self.drive=Worker(self.root,config.get("drive",{}))

    def server_close(self):
        self.drive.close()
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    server_version="BladedBolt/1.0"

    def setup(self):
        self.request.settimeout(20)
        super().setup()

    def log_message(self,*_):
        pass

    def handle_error(self,_):
        pass

    def respond(self,body,status=200,mime="application/json; charset=utf-8",filename=None):
        raw=body if isinstance(body,bytes) else pack(body).encode()
        self.send_response(status)
        for name,value in {"Content-Type":mime,"Content-Length":str(len(raw)),"Cache-Control":"no-store",
                           "X-Content-Type-Options":"nosniff","X-Frame-Options":"DENY","Referrer-Policy":"no-referrer",
                           "Cross-Origin-Resource-Policy":"same-origin","Content-Security-Policy":CSP}.items():
            self.send_header(name,value)
        if filename:
            self.send_header("Content-Disposition",f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(raw)

    def allowed(self,post):
        if self.headers.get_all("Host")!=[self.server.origin[7:]]:
            self.respond({"error":"Invalid local host."},403)
            return False
        if self.headers.get("Sec-Fetch-Site")=="cross-site" and (post or self.path.startswith("/api/")):
            self.respond({"error":"Cross-site request refused."},403)
            return False
        if post and (self.headers.get_all("Origin")!=[self.server.origin] or
                     not secrets.compare_digest(self.headers.get("X-Nebula-Token","").encode(),self.server.token.encode())):
            self.respond({"error":"Invalid request origin or local token."},403)
            return False
        return True

    def do_GET(self):
        self.run_request(False)

    def do_POST(self):
        self.run_request(True)

    def run_request(self,post):
        try:
            if not self.allowed(post):
                return
            url=urlsplit(self.path)
            if not post and url.path in STATIC:
                name=STATIC[url.path]
                if name=="index.html":
                    data=(ROOT/"static"/name).read_text(encoding="utf-8").replace("__LOCAL_TOKEN__",self.server.token).encode()
                else:
                    data=(ROOT/"static"/name).read_bytes()
                self.respond(data,mime=("text/javascript" if name.endswith((".js",".mjs")) else mimetypes.guess_type(name)[0] or "application/octet-stream")+"; charset=utf-8")
                return
            if not url.path.startswith("/api/"):
                self.respond({"error":"Route not found."},404)
                return
            args={k:v[0] for k,v in parse_qs(url.query,keep_blank_values=True).items()}
            route=url.path[5:]
            if post:
                if self.headers.get("Transfer-Encoding") or self.headers.get_content_type()!="application/json" or len(self.headers.get_all("Content-Length",[]))!=1:
                    self.respond({"error":"Expected a bounded JSON request."},415)
                    return
                size=int(self.headers.get("Content-Length","0"))
                if not 0<size<=MAX_BODY:
                    self.respond({"error":"Request exceeds the local size limit."},413)
                    return
                args=json.loads(self.rfile.read(size))
                if not isinstance(args,dict):
                    raise ValueError("Expected a JSON object.")
            with opened(self.server.root) as db:
                output=self.post(db,route,args) if post else self.get(db,route,args)
            self.respond(output)
        except (BrokenPipeError,ConnectionResetError,TimeoutError):
            return
        except (Conflict,fractal.Conflict) as error:
            self.respond({"error":str(error)},409)
        except (ValueError,TypeError,KeyError,AttributeError,UnicodeError) as error:
            self.respond({"error":str(error)[:450]},400)
        except (OSError,sqlite3.Error):
            self.respond({"error":"Local file, database or connection operation failed."},503)

    def get(self,db,route,args):
        if route=="health":
            return {"version":VERSION,"ready":True,"loopback":True}
        if route=="state":
            return state(db,None if args.get("all")=="1" else args.get("scope",""))
        if route=="receipts":
            return {"receipts":receipt_list(db,args.get("q",""))}
        if route=="revisions":
            return {"revisions":[{"revision":r[0],"at":r[2],**json.loads(r[1])} for r in db.execute(
                "SELECT revision,data,at FROM revisions WHERE id=? ORDER BY revision DESC LIMIT 100",(args.get("id"),))]}
        if route=="clock-history":
            return {"revisions":[json.loads(r[0]) for r in db.execute("SELECT data FROM clock_history WHERE session=? ORDER BY revision DESC",(args.get("id"),))]}
        if route=="task-plan-id":
            return {"id":key("planning",args.get("task"))}
        if route=="connections":
            try:
                navigator_file(self.server.config)
                nav="ready"
            except ValueError as error:
                nav=str(error)
            return {"ollama":self.server.jobs.models(),"drive":self.server.drive.states(),
                    "navigator":nav,"bridge":"A:M export ready · Google Tasks submission disabled",
                    "disk_free":shutil.disk_usage(self.server.root).free}
        if route=="search":
            scope=None if args.get("all")=="1" else args.get("scope","")
            q=args.get("q","")
            results=model.search(db,scope,q)
            with contextlib.suppress(sqlite3.Error):
                mem=fractal.Memory(db)
                scopes=[p["id"] for p in records(db,kind="project")]+[""] if scope is None else [scope]
                for project in scopes:
                    for record in mem.pack(model.memory_session(db,project),q):
                        results.append({"id":record["id"],"kind":"memory","scope":project,
                                        "data":{"title":record["title"],"body":record["text"]}})
            for item in receipt_list(db,q)[:8] if q and scope is None else []:
                results.append({"id":item["operation_id"],"kind":"receipt","scope":"","data":{"title":item["action"],"body":pack(item)}})
            return {"records":results[:150]}
        if route=="chat":
            return self.server.jobs.lookup(args.get("id")).info()
        raise ValueError("Unknown local read route.")

    def post(self,db,route,args):
        operations={"edit":lambda:edit(db,args),"source":lambda:manual_import(db,args),
            "clock":lambda:clock.transition(db,args),"preview":lambda:migration.preview(db,args),
            "apply":lambda:migration.apply(db,args),"review":lambda:tasks.review(db,args),
            "admit":lambda:admit(db,args)}
        if route in operations:
            if route=="preview":
                with atomic(db):
                    return operations[route]()
            return write(db,route,args,operations[route])
        if route=="export":
            def generate():
                kind=args.get("kind")
                if kind not in {"draft","handoff"}:
                    raise ValueError("Choose a task or handoff export.")
                data=tasks.pick_reviewed(db,args.get("ids"),kind)
                return {"status":"exported_draft","content":tasks.export(data,"\t" if args.get("format")=="tsv" else ",")
                        if kind=="draft" else "\n\n".join("# "+r["title"]+"\n\n"+r["body"] for r in data)}
            return write(db,route,args,generate)
        if route=="navigator":
            entry=navigator_file(self.server.config)
            if not self.server.opener(entry.as_uri()):
                raise ValueError("Windows did not confirm a browser launch for Navigator.")
            return {"status":"launch_requested"}
        if route=="drive-auth":
            return {"url":self.server.drive.authorize(args.get("label"))}
        if route=="drive-refresh":
            if not self.server.drive.accounts():
                raise ValueError("Drive is not configured.")
            self.server.drive.wake.set()
            return {"status":"refresh_requested"}
        if route=="drive-disconnect":
            return {"notice":self.server.drive.disconnect(args.get("label"))}
        if route=="chat":
            return self.server.jobs.start(args)
        if route=="chat-cancel":
            job=self.server.jobs.lookup(args.get("id"))
            job.cancel()
            return job.info()
        if route=="memory" or route in CREATIVE:
            return donor_action(db,route,args)
        raise ValueError("Unknown local write route.")


def main():
    parser=argparse.ArgumentParser(description="Bladed Bolt Local "+VERSION)
    parser.add_argument("--config",help="Path to a local config.json")
    parser.add_argument("--data-root",help="Override just the data directory")
    parser.add_argument("--port",type=int)
    parser.add_argument("--no-browser",action="store_true")
    parser.add_argument("--ready-file")
    parser.add_argument("command",nargs="?",default="start",choices=["start","diagnose","backup","restore","upgrade","donor-preview","donor-copy"])
    parser.add_argument("paths",nargs="*")
    args=parser.parse_intermixed_args()
    try:
        cfg=load_config(args.config,args.data_root)
        root=Path(cfg["data_root"])
        paths=args.paths
        if args.command in {"restore","upgrade","donor-preview","donor-copy"}:
            if args.command=="donor-preview" and len(paths)==1:
                result=recovery.donor_preview(paths[0])[0]
            elif args.command in {"restore","upgrade","donor-copy"} and len(paths)==2:
                result=recovery.donor_copy(*paths,apply=True) if args.command=="donor-copy" else recovery.restore(*paths,upgrade=args.command=="upgrade")
            else:
                raise ValueError("Provide the input archive/data directory and a new destination (preview only needs input).")
            print(json.dumps(result,indent=2,ensure_ascii=True))
            return 0
        if args.command=="diagnose":
            import platform
            free=shutil.disk_usage(root.anchor).free if Path(root.anchor).exists() else None
            info={"version":VERSION,"windows":platform.platform(),"python":platform.python_version(),"sqlite":sqlite3.sqlite_version,
                  "data_root":str(root),"drive_free_bytes":free,"ollama":model.Jobs(root,cfg.get("ollama",{})).models(),
                  "drive_accounts_configured":len(cfg.get("drive",{}).get("accounts",[])),"bind":"127.0.0.1"}
            if (root/"desk.sqlite3").is_file():
                with opened(root) as db:
                    info["database"]=recovery.db_stats(db)
            print(json.dumps(info,indent=2,ensure_ascii=True))
            return 0 if free is not None else 2
        if args.command=="backup":
            if not (root/"desk.sqlite3").is_file():
                raise ValueError("Start the selected data directory once before making a backup.")
            destination=Path(paths[0]) if paths else root.parent/"backups"/("Bladed-Bolt-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f")+".zip")
            print(json.dumps({"archive":str(destination),"manifest":recovery.backup(root,destination,cfg)},indent=2))
            return 0
        if not Path(root.anchor).exists():
            raise ValueError("Configured drive is unavailable. Choose an existing drive.")
        if shutil.disk_usage(root.anchor).free<100*1024**2:
            raise ValueError("Less than 100 MiB free on the data drive. Choose another data root.")
        if args.port is not None:
            if not 0<=args.port<=65535:
                raise ValueError("Port must be between 0 and 65535.")
            cfg["port"]=args.port
        initialize(root)
        with Desk(cfg) as desk:
            desk.drive.start()
            if desk.bind_fallback:
                print("Requested port occupied. Using an available loopback port.",flush=True)
            print("Bladed Bolt Local "+VERSION+" is available at "+desk.origin,flush=True)
            if args.ready_file:
                Path(args.ready_file).write_text(desk.origin,encoding="utf-8")
            if not args.no_browser:
                webbrowser.open(desk.origin)
            try:
                desk.serve_forever()
            except KeyboardInterrupt:
                pass
        return 0
    except (OSError,ValueError,sqlite3.Error,KeyError) as error:
        print("Bladed Bolt: "+str(error),file=sys.stderr)
        return 2


if __name__=="__main__":
    sys.exit(main())
