"""Bounded refresh and durable per-account checkpoint."""
import json
import threading
import time

from drive import FOLDER, Google, RemoteError, WindowsCredentials, authorize, request
from store import atomic, get, key, now, opened, pack, records, save


def status(db, label):
    prior=db.execute("SELECT data FROM drive_state WHERE account=?",(label,)).fetchone()
    return json.loads(prior[0]) if prior else {}


def set_status(db, label, **fields):
    payload={**status(db,label),**fields,"updated":now()}
    db.execute("INSERT INTO drive_state VALUES (?,?) ON CONFLICT(account) DO UPDATE SET data=excluded.data",
               (label,pack(payload)))


def reconcile(root, account, provider, cap):
    label=account["label"]
    with opened(root) as db:
        prior_status=status(db,label)
        checkpoint=prior_status.get("checkpoint")
        set_status(db,label,state="refreshing",error="")
    try:
        principal=provider.account_id()
        known=prior_status.get("principal")
        if known and principal!=known:
            raise ValueError("Google account differs from the original mapping. Use a distinct account label.")
        with opened(root) as db:
            set_status(db,label,principal=principal)
        if checkpoint:
            try:
                next_token,removed=provider.changes(checkpoint)
            except RemoteError as error:
                if error.status!=410:
                    raise
                next_token,removed=provider.checkpoint(),set()
        else:
            next_token,removed=provider.checkpoint(),set()
        all_seen=set()
        faults=[]
        count=0
        with opened(root) as db:
            previous=[r for r in records(db,kind="source") if r["data"].get("account")==label and r["data"].get("provider")=="drive"]
            sizes={r["id"]:len(r["data"].get("body","").encode()) for r in previous}
            running=sum(sizes.values())
            for mapping in account.get("folders") or [{"id":"","scope":""}]:
                scope=mapping.get("scope","")
                if scope and not get(db,scope):
                    raise ValueError("A Drive folder maps to a missing local project.")
                for item in provider.discover(mapping["id"]):
                    if item.get("mimeType")==FOLDER:
                        continue
                    rid=key("drive",label,item["id"],scope)
                    if rid in all_seen or item["id"] in removed:
                        continue
                    all_seen.add(rid)
                    count+=1
                    if count>600:
                        raise ValueError("Discovery exceeds 600 files per refresh. Map smaller folders.")
                    prior=get(db,rid)
                    old=prior["data"] if prior else {}
                    stamp=item.get("version") or item.get("modifiedTime")
                    if stamp and stamp==old.get("source_revision") and old.get("freshness")=="cached":
                        continue
                    meta={"title":item["name"],"provider":"drive","account":label,"provider_id":item["id"],
                          "url":item.get("webViewLink","https://drive.google.com/open?id="+item["id"]),
                          "mime":item["mimeType"],"source_revision":stamp,"source_modified":item.get("modifiedTime")}
                    try:
                        body,digest=provider.content(item)
                        size=len(body.encode())
                        if running-sizes.get(rid,0)+size>cap:
                            raise ValueError("Configured cache limit reached.")
                        running+=size-sizes.get(rid,0)
                        sizes[rid]=size
                        snapshot={**meta,"body":body,"sha256":digest,"cached_at":now(),"freshness":"cached"}
                    except (ValueError,RemoteError,OSError) as error:
                        message=str(error) if isinstance(error,(ValueError,RemoteError)) else "Drive is unreachable."
                        unsupported=message.startswith(("Unsupported","Source exceeds","Exported slide text exceeds"))
                        if not unsupported:
                            faults.append(message)
                        snapshot={**meta,"freshness":"unsupported" if unsupported else "stale",
                                  "error":message,"last_cached_revision":old.get("source_revision")}
                        for field in ("body","sha256","cached_at"):
                            if field in old:
                                snapshot[field]=old[field]
                    with atomic(db):
                        save(db,rid,"source",scope,snapshot,prior["revision"] if prior else 0)
            with atomic(db):
                for prior in previous:
                    rid=prior["id"]
                    data=prior["data"]
                    if rid not in all_seen and data.get("freshness")!="removed":
                        # Successful enumeration only. Partial failures never imply deletion.
                        save(db,rid,"source",prior["scope"],{**data,"freshness":"removed",
                             "error":"Source missing, outside the mapping, or access revoked."},prior["revision"])
                if faults:
                    set_status(db,label,state="stale",error=faults[0],items=count,failures=len(faults))
                else:
                    set_status(db,label,state="current",error="",items=count,failures=0,
                               checkpoint=next_token,last_success=now())
        return not faults
    except (RemoteError,OSError,ValueError,KeyError) as error:
        with opened(root) as db:
            was_current=status(db,label).get("last_success")
            set_status(db,label,state="stale" if was_current else ("offline" if isinstance(error,OSError) else "error"),
                       error=str(error) if isinstance(error,(ValueError,RemoteError)) else "Drive refresh did not finish.")
        return False


class Worker:
    def __init__(self,root,config, credential_factory=WindowsCredentials, provider_factory=Google):
        self.root,self.config=root,config
        self.credential_factory,self.provider_factory=credential_factory,provider_factory
        self.wake,self.stop=threading.Event(),threading.Event()
        self.lock=threading.Lock()
        self.pending=set()
        self.thread=None

    def accounts(self):
        return self.config.get("accounts",[]) if self.config.get("enabled") else []

    def account(self,label):
        for account in self.accounts():
            if label==account["label"]:
                return account
        raise ValueError("Add and enable this account in config.json, then restart.")

    def states(self):
        with opened(self.root) as db:
            output=[]
            for account in self.accounts():
                label=account["label"]
                base=status(db,label)
                try:
                    configured=bool(self.credential_factory().get(account))
                    state=base.get("state","authorized") if configured else ("authorizing" if label in self.pending else "not_configured")
                except ValueError as error:
                    state="error"
                    base["error"]=str(error)
                output.append({"label":label,"state":state,
                               **{k:base[k] for k in ("updated","last_success","error","items","failures") if k in base}})
            return output

    def authorize(self,label):
        account=self.account(label)
        with self.lock:
            if label in self.pending:
                raise ValueError("This account already has a consent window.")
            credentials=self.credential_factory()
            self.pending.add(label)

        def done(error):
            with self.lock:
                self.pending.discard(label)
                with opened(self.root) as db:
                    set_status(db,label,state="error" if error else "authorized",error=error)
            self.wake.set()
        try:
            return authorize(account,credentials,done)
        except BaseException:
            with self.lock:
                self.pending.discard(label)
            raise

    def disconnect(self,label):
        account=self.account(label)
        if not self.lock.acquire(blocking=False):
            raise ValueError("Refresh in progress. Try again when it finishes.")
        try:
            if label in self.pending:
                raise ValueError("Close or finish the current authorization first.")
            credentials=self.credential_factory()
            refresh=credentials.get(account)
            notice=""
            if refresh:
                try:
                    request("oauth2.googleapis.com","/revoke",method="POST",form={"token":refresh})
                except (RemoteError,OSError):
                    notice="Local credential removed. Revoke the app in your Google Account if needed."
            credentials.remove(account)
            with opened(self.root) as db:
                set_status(db,label,state="not_configured",checkpoint=None,error=notice)
            return notice
        finally:
            self.lock.release()

    def run_once(self):
        if not self.lock.acquire(blocking=False):
            return False
        success=True
        try:
            for account in self.accounts():
                if self.stop.is_set():
                    break
                try:
                    credentials=self.credential_factory()
                    if credentials.get(account):
                        success=reconcile(self.root,account,self.provider_factory(account,credentials),
                                          self.config.get("cache_cap_bytes",5*1024**3)) and success
                except (ValueError,OSError):
                    success=False
        finally:
            self.lock.release()
        return success

    def run(self):
        interval=max(1,self.config.get("refresh_minutes",15))*60
        retry=15
        while not self.stop.is_set():
            self.wake.clear()
            passed=self.run_once()
            if passed:
                retry=15
            self.wake.wait(interval if passed else min(interval,retry))
            if not passed:
                retry=min(interval,retry*2)

    def start(self):
        if self.accounts():
            self.thread=threading.Thread(target=self.run,daemon=True)
            self.thread.start()

    def close(self):
        self.stop.set()
        self.wake.set()
