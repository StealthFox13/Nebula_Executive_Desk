import base64
import csv
import io
import json
import sqlite3
from scratch import working_directory
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import app
import clock
import migration
import model
import recovery
import tasks
from drive import Google, RemoteError
from drive_worker import reconcile, status
from store import Conflict, atomic, get, initialize, key, manual_import, opened, pack, records, save, write


class Acceptance(unittest.TestCase):
    def setUp(self):
        self.temp=working_directory(Path.cwd(),"Bolt acceptance \u00e9 ")
        self.addCleanup(self.temp.__exit__,None,None,None)
        self.parent=self.temp.__enter__()
        self.root=self.parent/"desk"
        initialize(self.root)
        self.con=opened(self.root)
        self.db=self.con.__enter__()
        self.addCleanup(self.con.__exit__,None,None,None)

    def project(self,rid="example"):
        return app.edit(self.db,{"id":rid,"kind":"project","data":{"title":"Synthetic project","type":"Project"}})["record"]

    def operation(self,n,verb,at,**extra):
        request={"op":n,"verb":verb,**extra}
        return write(self.db,"clock",request,lambda:clock.transition(self.db,request,at))["session"]

    def test_at03_project_identity(self):
        p=self.project()
        for revision,name,archived in [(1,"Sample world",True),(2,"New world",False)]:
            p=app.edit(self.db,{"id":p["id"],"revision":revision,"kind":"project",
                       "data":{"title":name,"type":"World","order":10,"archived":archived}})["record"]
        with opened(self.root) as fresh:
            new=get(fresh,p["id"])
        self.assertEqual(new["data"]["aliases"],["Synthetic project","Sample world"])
        self.assertEqual(new["data"]["type"],"World")
        self.assertFalse(new["data"]["archived"])

    def test_at04_at06_sources_and_scope(self):
        self.project()
        body={"scope":"example","name":"sample.md","encoded":base64.b64encode(b"Synthetic evidence").decode()}
        first=manual_import(self.db,body)["record"]
        self.assertEqual(manual_import(self.db,body)["status"],"duplicate_snapshot")
        edit={**body,"encoded":base64.b64encode(b"Synthetic revised value").decode()}
        self.assertEqual(manual_import(self.db,edit)["record"]["revision"],2)
        self.assertEqual(model.context(self.db,"example",[first["id"]])[0]["revision"],2)
        self.assertEqual(len(model.search(self.db,"example","revised")),1)
        with self.assertRaises(ValueError):
            model.context(self.db,"",[first["id"]])
        for name,raw in (("../escape.md",b"x"),("file.pdf",b"x"),("oversized.txt",b"x"*131073),("invalid.txt",b"\xfe\xff")):
            with self.assertRaises(ValueError):
                manual_import(self.db,{**body,"name":name,"encoded":base64.b64encode(raw).decode()})

    def test_at07_mirror_and_overrides(self):
        raw="List,Task ID,Title,Notes,Due Date,Status,List ID,Updated\nSynthetic,t,Example,P1 evidence,,needsAction,A,2026-11-26"
        for account in ("A","B"):
            for source in (raw,raw.replace("Action,A,","Action,B,")):
                for rid,kind,scope,data in tasks.mirror_input(source,",",account,""):
                    save(self.db,rid,kind,scope,data,0)
        rows=tasks.planning(self.db)
        self.assertEqual(len(rows),4)
        self.assertTrue(all(r["data"]["due"]=="" for r in rows))
        target=rows[0]
        app.edit(self.db,{"id":key("planning",target["id"]),"kind":"planning",
            "data":{"title":"Override","task_id":target["id"],"priority":"","lane":"Blocked"}})
        override=next(r for r in tasks.planning(self.db) if r["id"]==target["id"])
        self.assertEqual((override["effective_priority"],override["effective_lane"]),("","Blocked"))

    def test_at08_bridge_contract_and_review(self):
        start={"list":"Upstream","task_id":"id","title":"Synthetic","body":"=1+1\nnew line"}
        data={**start,"action":"MOVE_TO_LIST","destination":"Downstream"}
        sequence=[data,{**start,"action":"REORDER_TASK","previous":"before"},
                       {**start,"action":"PREVIEW_DELETE","confirmation":"opaque"}]
        for delimiter in ("\t",","):
            outputs=list(csv.reader(io.StringIO(tasks.export(sequence,delimiter)),delimiter=delimiter))
            self.assertTrue(all(len(row)==13 and row[6:9]==["","",""] for row in outputs))
            self.assertEqual([outputs[0][10],outputs[1][11],outputs[2][12]],["Downstream","before","opaque"])
            self.assertTrue(outputs[0][4].startswith("'="))
        current=tasks.export(sequence,",")
        self.assertEqual(tasks.queue_input(current,",")[2]["confirmation"],"opaque")
        self.assertEqual(tasks.queue_input("CREATE,Nebula,,Synthetic,,,,,,\n",",")[0]["action"],"CREATE")
        with self.assertRaises(ValueError):
            tasks.row({**data,"action":"DELETE_TASK"})
        with self.assertRaises(ValueError):
            tasks.row({**data,"previous":"not_allowed"})
        r=app.edit(self.db,{"kind":"draft","data":data})["record"]
        with self.assertRaises(ValueError):
            tasks.pick_reviewed(self.db,[r["id"]],"draft")
        tasks.review(self.db,{"id":r["id"],"revision":1})
        self.assertEqual(tasks.pick_reviewed(self.db,[r["id"]],"draft")[0]["destination"],"Downstream")

    def test_at09_preview_partial_failure_replay_stale(self):
        export={"version":1,"records":[{"id":"one","kind":"note","payload":{"title":"One"}},
            {"id":"two","kind":"note","payload":{"title":"Two"}},{"id":"two","kind":"document","payload":{"title":"Duplicate"}}]}
        p=migration.preview(self.db,{"source":"hosted","raw":pack(export)})
        self.assertEqual([x["decision"] for x in p["rows"]],["create","create","reject"])
        save(self.db,"two","note","",{"title":"Competing edit"},0)
        args={"op":"import","preview_id":p["preview_id"],"selected":[0,1,2]}
        result=write(self.db,"apply",args,lambda:migration.apply(self.db,args))
        self.assertEqual([x["outcome"] for x in result["outcomes"]],["create","rejected","reject"])
        self.assertEqual(write(self.db,"apply",args,lambda:None),result)
        again=migration.preview(self.db,{"source":"hosted","raw":pack(export)})
        self.assertEqual([x["decision"] for x in again["rows"]],["skip","update","reject"])

    def test_at10_office_clock_durable_exact_two_dst_boundaries(self):
        start="2026-11-01T06:30:00.000+00:00"
        s=self.operation("in","in",start)
        self.assertEqual(self.operation("in","in",start)["id"],s["id"])
        with self.assertRaises(Conflict):
            self.operation("wrong-in","in",start)
        s=self.operation("b","break","2026-11-01T06:50:00.000+00:00",id=s["id"],revision=s["revision"])
        with opened(self.root) as restarted:
            self.assertEqual(clock.active(restarted)["state"],"On break")
        s=self.operation("r","resume","2026-11-01T07:05:00.000+00:00",id=s["id"],revision=s["revision"])
        with self.assertRaises(ValueError):
            self.operation("invalid","edit","2026-11-01T07:05:00.000+00:00",id=s["id"],revision=s["revision"],minutes=200)
        s=self.operation("b2","break","2026-11-01T07:20:00.000+00:00",id=s["id"],revision=s["revision"])
        with self.assertRaises(Conflict):
            self.operation("stale","out","2026-11-01T07:30:00.000+00:00",id=s["id"],revision=1)
        s=self.operation("out","out","2026-11-01T07:30:00.000+00:00",id=s["id"],revision=s["revision"],minutes=5,notes="Synthetic")
        self.assertEqual((s["gross_ms"],s["break_ms"],s["net_ms"]),(3600000,1500000,1800000))
        self.assertEqual(s["value_numerator"]/s["value_denominator"],22.5)
        self.assertTrue(all(b["end"] for b in s["breaks"]))
        self.assertEqual(clock.milliseconds("2026-03-08T01:55:00-06:00","2026-03-08T03:05:00-05:00"),600000)
        self.assertEqual(clock.milliseconds("2026-11-25T23:50:00-06:00","2026-11-26T00:05:00-06:00"),900000)
        self.assertEqual(self.db.execute("SELECT count(*) FROM clock_history").fetchone()[0],5)

    def test_at10_concurrent_double_start(self):
        barrier=threading.Barrier(2)
        outcomes=[]
        def start(op_id):
            with opened(self.root) as con:
                barrier.wait()
                payload={"op":op_id,"verb":"in"}
                try:
                    write(con,"clock",payload,lambda:clock.transition(con,payload))
                    outcomes.append("saved")
                except Conflict:
                    outcomes.append("conflict")
        first,second=(threading.Thread(target=start,args=(str(i),)) for i in range(2))
        first.start();second.start();first.join();second.join()
        self.assertCountEqual(outcomes,["saved","conflict"])

    def test_at11_legacy_deduction_not_repeated(self):
        row={"version":1,"records":[{"id":"historic","kind":"time","project":"willow",
            "payload":{"clockType":"willow_office","started":"2026-11-26T15:00:00Z","ended":"2026-11-26T17:00:00Z",
                       "offlineMinutes":20,"grossMinutes":120,"minutes":100,"notes":"Synthetic"}}]}
        p=migration.preview(self.db,{"source":"hosted","raw":pack(row)})
        with atomic(self.db):
            migration.apply(self.db,{"preview_id":p["preview_id"],"selected":[0,1]})
        [s]=clock.history(self.db)
        self.assertEqual(s["net_ms"],6000000)
        self.assertEqual(s["manual_seconds"],1200)
        self.assertEqual(get(self.db,"historic")["data"]["minutes"],100)

    def test_at12_navigator_migration(self):
        data={"format":"noera-navigator-backup","schemaVersion":3,"workspace":{"workspaceId":"noera-archivist-private",
              "knowledgeTopics":{"x":{"title":"Plate tectonics","paper":{"book":"Example","pages":"2–4","stage":"planned"},"source":"https://example.org"}},
              "knowledgeRecords":{"z":{"title":"Linked note","topic":"x","original":"Example"},
                                  "y":{"title":"Unlinked note","topic":"missing"}}}}
        a={"source":"navigator","raw":pack(data)}
        p=migration.preview(self.db,a)
        self.assertTrue(any("Missing original" in r["warning"] for r in p["rows"]))
        with atomic(self.db):
            migration.apply(self.db,{"preview_id":p["preview_id"],"selected":[0,1,2]})
        topic=get(self.db,key("navigator-topic","x"))["data"]
        self.assertEqual((topic["book"],topic["page"],topic["paper_status"]),("Example","2–4","planned"))
        self.assertTrue(all(r["decision"]=="skip" for r in migration.preview(self.db,a)["rows"]))

    def test_at13_navigator_allowlist(self):
        folder=self.parent/"nav"
        folder.mkdir()
        (folder/"entry.html").write_text("synthetic")
        cfg={"navigator":{"allowed_root":str(folder),"entry_file":"entry.html"}}
        self.assertEqual(app.navigator_file(cfg),folder/"entry.html")
        cfg["navigator"]["entry_file"]="../escape.html"
        with self.assertRaises(ValueError):
            app.navigator_file(cfg)
        cfg["navigator"]["entry_file"]="missing.html"
        with self.assertRaises(ValueError):
            app.navigator_file(cfg)

    def test_at14_drive_provider_checkpoint_and_stale(self):
        account={"label":"Synthetic Drive","folders":[{"id":"folder-1","scope":""}]}
        class Mock:
            seen=[]
            disappeared=False
            offline=False
            def account_id(self):return "synthetic"
            def checkpoint(self):return "page-1"
            def changes(self,token):
                self.seen.append(token)
                if self.offline:raise OSError("offline")
                return "page-2",{"doc"} if self.disappeared else set()
            def discover(self,folder):
                self.seen.append(folder)
                if not self.disappeared:
                    yield {"id":"doc","name":"Synthetic doc","mimeType":"application/vnd.google-apps.document","version":"1"}
            def content(self,file):return "cached body","digest"
        m=Mock()
        self.assertTrue(reconcile(self.root,account,m,1024*1024))
        self.assertEqual(m.seen,["folder-1"])
        m.offline=True
        self.assertFalse(reconcile(self.root,account,m,1024*1024))
        self.assertEqual(status(self.db,account["label"])["checkpoint"],"page-1")
        self.assertEqual(status(self.db,account["label"])["state"],"stale")
        self.assertEqual(records(self.db,kind="source")[0]["data"]["body"],"cached body")
        m.offline=False;m.disappeared=True
        self.assertTrue(reconcile(self.root,account,m,1024*1024))
        self.assertEqual(records(self.db,kind="source")[0]["data"]["freshness"],"removed")
        self.assertEqual(status(self.db,account["label"])["checkpoint"],"page-2")

    def test_at14_google_pagination_exports_and_folder_scope(self):
        class Transport(Google):
            calls=[]
            def __init__(self):pass
            def get(self,path,params=None,raw=False):
                self.calls.append((path,params))
                if path.startswith("files/selected"):
                    return {"mimeType":"application/vnd.google-apps.folder","driveId":"test-drive"}
                if path.endswith("/export"):
                    return b"synthetic"
                if path=="files" and params.get("pageToken"):
                    return {"files":[{"id":"b","name":"B","mimeType":"text/plain"}]}
                return {"files":[{"id":"a","name":"A","mimeType":"application/vnd.google-apps.document"}],"nextPageToken":"next"}
        t=Transport()
        self.assertEqual([r["id"] for r in list(t.discover("selected"))],["a","b"])
        self.assertEqual(t.calls[1][1]["driveId"],"test-drive")
        text,_=t.content({"mimeType":"application/vnd.google-apps.document","id":"a","name":"A"})
        self.assertEqual(text,"synthetic")
        self.assertEqual(t.calls[-1][1]["mimeType"],"text/plain")

    def test_at15_at16_reference_receipts(self):
        args={"op":"policy-link","kind":"protocol","id":"tbp-master-002","revision":1,
              "data":{"title":"Reference","version":"2.0.0-rc.1","url":"https://example.org/tbp"}}
        write(self.db,"edit",args,lambda:app.edit(self.db,args))
        state=app.state(self.db,"")
        self.assertEqual(state["identity"],"provisional")
        self.assertEqual(state["protocol"]["data"]["status"],"review_candidate")
        self.assertEqual(state["latest_receipt"]["provider_status"],"not_submitted")
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM revisions WHERE id='tbp-master-002'").fetchone()[0],2)
        with self.assertRaises(ValueError):app.admit(self.db,{"policy":"testing","source":"example"})
        app.admit(self.db,{"policy":"synthetic policy","source":"synthetic","approved":True})
        self.assertEqual(app.state(self.db,"")["identity"],"owner_admitted")

    def test_at18_backup_restore_and_upgrade(self):
        self.project()
        self.operation("start","in","2026-11-26T15:00:00.000+00:00")
        p=self.parent/"snapshot.zip"
        stats=recovery.backup(self.root,p,{"drive":{"accounts":[{"label":"test","client_secret":"SYNTHETIC_SECRET"}]}})
        with zipfile_open(p) as z:
            self.assertNotIn(b"SYNTHETIC_SECRET",z.read("config.portable.json"))
        other=self.parent/"restored"
        self.assertEqual(recovery.restore(p,other)["counts"],stats["counts"])
        with opened(other) as db:
            self.assertIsNotNone(clock.active(db))
        with self.assertRaises(ValueError):
            recovery.restore(p,other)
        self.db.execute("DROP INDEX revision_by_time")
        self.db.execute("PRAGMA user_version=1")
        old=self.parent/"old.zip"
        recovery.backup(self.root,old,{})
        self.assertEqual(recovery.restore(old,self.parent/"upgrade",True)["schema"],2)
        self.assertEqual(self.db.execute("PRAGMA user_version").fetchone()[0],1)

    def test_at18_synthetic_donor_identity_and_documents(self):
        donor=self.parent/"donor"
        donor.mkdir()
        source=sqlite3.connect(donor/"state.sqlite3")
        with source:
            source.execute("CREATE TABLE documents(session,source,digest,content,at)")
            source.execute("INSERT INTO documents VALUES('scope','fixture.md','hash','Synthetic data','2026')")
        source.close()
        from donor.owner_identity import sha
        bundle={"schema":"nebula.owner-identity/v1","source":"fixture","policy":"fixture","source_sha256":sha("fixture"),
                "policy_sha256":sha("fixture"),"imported_at":"2026"}
        (donor/"owner-identity.json").write_text(pack(bundle),encoding="utf-8")
        target=self.parent/"donor-workspace"
        self.assertTrue(recovery.donor_copy(donor,target)["identity"])
        self.assertFalse(target.exists())
        recovery.donor_copy(donor,target,True)
        with opened(target) as db:
            self.assertEqual(app.state(db,"")["identity"],"owner_admitted")
            self.assertEqual(len(records(db,kind="source")),1)

    def test_at17_http_request_guard(self):
        cfg={"data_root":str(self.root),"port":0}
        with app.Desk(cfg) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                def check(path,headers=None,data=None,status=200):
                    requ=urllib.request.Request(server.origin+path,headers=headers or {},data=data)
                    try:
                        with urllib.request.urlopen(requ,timeout=5) as res:
                            self.assertEqual(res.status,status);return res
                    except urllib.error.HTTPError as err:
                        if status==200:raise
                        self.assertEqual(err.code,status);err.close()
                check("/api/health")
                check("/api/health",{"Host":"demo.invalid"},status=403)
                check("/api/edit",data=b"{}",status=403)
                check("/api/edit",{"Origin":"https://example.org","X-Nebula-Token":server.token},b"{}",403)
                check("/api/edit",{"Origin":server.origin,"X-Nebula-Token":server.token},b"{}",415)
                check("/%2e%2e/store.py",status=404)
            finally:
                server.shutdown();thread.join(5)


def zipfile_open(path):
    import zipfile
    return zipfile.ZipFile(path)


if __name__=="__main__":
    unittest.main()
