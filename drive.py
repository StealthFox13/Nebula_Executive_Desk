"""Read-only Google Drive transport, Windows Credential Manager, and local refresh worker."""
import base64
import ctypes
import hashlib
import http.client
import io
import json
import re
import secrets
import threading
import time
import zipfile
from ctypes import wintypes as w
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import parse_qs, quote, urlencode, urlsplit
from xml.etree import ElementTree

from store import atomic, get, key, now, opened, pack, save, sha

FILES = "id,name,mimeType,modifiedTime,version,webViewLink,parents,trashed,size,driveId,shortcutDetails"
FOLDER = "application/vnd.google-apps.folder"
SHORTCUT = "application/vnd.google-apps.shortcut"
EXPORTS = {"application/vnd.google-apps.document":"text/plain",
           "application/vnd.google-apps.spreadsheet":"text/csv",
           "application/vnd.google-apps.presentation":"application/vnd.openxmlformats-officedocument.presentationml.presentation"}
LIMIT = 1024*1024
SCOPE = "https://www.googleapis.com/auth/drive.readonly"


class RemoteError(RuntimeError):
    def __init__(self, status, retry=0):
        self.status, self.retry = status, retry
        super().__init__(f"Google returned HTTP {status}.")


class Credential(ctypes.Structure):
    _fields_ = [("Flags",w.DWORD),("Type",w.DWORD),("TargetName",w.LPWSTR),
                ("Comment",w.LPWSTR),("LastWritten",w.FILETIME),("CredentialBlobSize",w.DWORD),
                ("CredentialBlob",ctypes.POINTER(ctypes.c_ubyte)),("Persist",w.DWORD),
                ("AttributeCount",w.DWORD),("Attributes",ctypes.c_void_p),
                ("TargetAlias",w.LPWSTR),("UserName",w.LPWSTR)]


class WindowsCredentials:
    def __init__(self):
        if not hasattr(ctypes,"WinDLL"):
            raise ValueError("Windows Credential Manager is required for live OAuth.")
        api = ctypes.WinDLL("advapi32",use_last_error=True)
        ptr = ctypes.POINTER(Credential)
        self.read = api.CredReadW
        self.read.argtypes = [w.LPCWSTR,w.DWORD,w.DWORD,ctypes.POINTER(ptr)]
        self.write = api.CredWriteW
        self.write.argtypes = [ptr,w.DWORD]
        self.free = api.CredFree
        self.free.argtypes = [ctypes.c_void_p]
        self.delete = api.CredDeleteW
        self.delete.argtypes = [w.LPCWSTR,w.DWORD,w.DWORD]

    def name(self, account):
        return "BladedBoltLocal:GoogleDrive:" + key(account["label"],account["client_id"])

    def get(self, account):
        pointer = ctypes.POINTER(Credential)()
        if not self.read(self.name(account),1,0,ctypes.byref(pointer)):
            if ctypes.get_last_error()==1168:
                return None
            raise ValueError("Could not read Windows Credential Manager.")
        try:
            record = pointer.contents
            return ctypes.string_at(record.CredentialBlob,record.CredentialBlobSize).decode()
        finally:
            self.free(pointer)

    def put(self, account, token):
        raw = token.encode()
        blob = (ctypes.c_ubyte*len(raw)).from_buffer_copy(raw)
        item = Credential(Type=1,TargetName=self.name(account),CredentialBlobSize=len(raw),
                          CredentialBlob=blob,Persist=2,UserName="Google Drive desktop token")
        if not self.write(ctypes.byref(item),0):
            raise ValueError("Could not save token to Windows Credential Manager.")

    def remove(self, account):
        if not self.delete(self.name(account),1,0) and ctypes.get_last_error()!=1168:
            raise ValueError("Could not remove the Windows credential.")


def request(host,path,*,method="GET",headers=None,form=None,max_bytes=LIMIT):
    conn = http.client.HTTPSConnection(host,timeout=12)
    try:
        actual = dict(headers or {})
        if form is not None:
            actual["Content-Type"]="application/x-www-form-urlencoded"
        conn.request(method,path,urlencode(form) if form is not None else None,actual)
        response=conn.getresponse()
        data=response.read(max_bytes+1)
        if response.status!=200:
            retry=response.getheader("Retry-After","0")
            raise RemoteError(response.status,min(60,int(retry)) if retry.isdigit() else 0)
        if len(data)>max_bytes:
            raise ValueError("Source exceeds the cache file limit.")
        return data
    finally:
        conn.close()


def client_fields(account):
    return {"client_id":account["client_id"],"client_secret":account.get("client_secret","")}


def authorize(account, credentials, done):
    """Return consent URL immediately; finish on a dedicated ephemeral loopback callback."""
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    nonce = secrets.token_urlsafe(32)

    class Callback(BaseHTTPRequestHandler):
        def log_message(self,*_):
            pass

        def do_GET(self):
            args = parse_qs(urlsplit(self.path).query)
            if self.headers.get("Host")!=f"127.0.0.1:{server.server_port}" or urlsplit(self.path).path!="/oauth" or not secrets.compare_digest(args.get("state",[""])[0],nonce):
                self.send_error(400,"Invalid OAuth callback")
                return
            try:
                if not args.get("code"):
                    raise ValueError("Consent was declined or unavailable.")
                data = json.loads(request("oauth2.googleapis.com","/token",method="POST",
                    form={**client_fields(account),"grant_type":"authorization_code","code":args["code"][0],
                          "redirect_uri":redirect,"code_verifier":verifier}))
                if not data.get("refresh_token"):
                    raise ValueError("Google did not return an offline refresh token.")
                if SCOPE not in data.get("scope","").split():
                    raise ValueError("Read-only Drive access was not granted.")
                credentials.put(account,data["refresh_token"])
                result = ""
            except (OSError,ValueError,RemoteError) as error:
                result = str(error) if isinstance(error,(ValueError,RemoteError)) else "Google connection failed."
            self.send_response(200 if not result else 400)
            self.send_header("Content-Type","text/plain; charset=utf-8")
            self.send_header("Cache-Control","no-store")
            self.end_headers()
            self.wfile.write(("Drive authorized. Return to Bladed Bolt." if not result else result).encode())
            done(result)
            server.finished = True

    server=HTTPServer(("127.0.0.1",0),Callback)
    server.timeout=1
    server.finished=False
    redirect=f"http://127.0.0.1:{server.server_port}/oauth"

    def wait():
        with server:
            deadline=time.monotonic()+180
            while not server.finished and time.monotonic()<deadline:
                server.handle_request()
            if not server.finished:
                done("Authorization window expired.")
    threading.Thread(target=wait,daemon=True).start()
    query=urlencode({**{"client_id":account["client_id"]},"response_type":"code","redirect_uri":redirect,
                     "scope":SCOPE,"access_type":"offline","prompt":"consent","state":nonce,
                     "code_challenge":challenge,"code_challenge_method":"S256"})
    return "https://accounts.google.com/o/oauth2/v2/auth?"+query


class Google:
    def __init__(self,account,credentials):
        self.account,self.credentials=account,credentials
        self.access=""

    def token(self):
        refresh=self.credentials.get(self.account)
        if not refresh:
            raise ValueError("Google Drive account is not authorized.")
        try:
            self.access=json.loads(request("oauth2.googleapis.com","/token",method="POST",
                form={**client_fields(self.account),"refresh_token":refresh,"grant_type":"refresh_token"}))["access_token"]
        except RemoteError as error:
            if error.status in (400,401):
                raise ValueError("Google authorization expired or was revoked. Reconnect the account.") from None
            raise

    def get(self,path,params=None,raw=False):
        if not self.access:
            self.token()
        for attempt in range(3):
            try:
                data=request("www.googleapis.com","/drive/v3/"+path+("?" + urlencode(params) if params else ""),
                             headers={"Authorization":"Bearer "+self.access})
                return data if raw else json.loads(data)
            except RemoteError as error:
                if attempt==2:
                    raise
                if error.status==401:
                    self.token()
                elif error.status in (403,429,500,502,503,504):
                    time.sleep(min(5,max(error.retry,2**attempt)))
                else:
                    raise

    def pages(self,path,params,field,maximum=40):
        params=dict(params)
        for _ in range(maximum):
            payload=self.get(path,params)
            if payload.get("incompleteSearch"):
                raise ValueError("Drive returned an incomplete search. Map an explicit folder.")
            yield from payload.get(field,[])
            if not payload.get("nextPageToken"):
                return
            params["pageToken"]=payload["nextPageToken"]
        raise ValueError("Drive discovery exceeded the page limit. Map smaller folders.")

    def account_id(self):
        return self.get("about",{"fields":"user(permissionId)"})["user"]["permissionId"]

    def checkpoint(self):
        return self.get("changes/startPageToken",{"supportsAllDrives":"true"})["startPageToken"]

    def changes(self,checkpoint):
        token=checkpoint
        removed=set()
        for _ in range(30):
            page=self.get("changes",{"pageToken":token,"supportsAllDrives":"true","includeItemsFromAllDrives":"true",
                                      "includeRemoved":"true","fields":"nextPageToken,newStartPageToken,changes(fileId,removed)"})
            removed.update(x["fileId"] for x in page.get("changes",[]) if x.get("removed"))
            if not page.get("nextPageToken"):
                return page["newStartPageToken"],removed
            token=page["nextPageToken"]
        raise ValueError("Drive change checkpoint has too many pages. Retry reconciliation.")

    def discover(self, folder):
        fields="nextPageToken,incompleteSearch,files("+FILES+")"
        if not folder:
            yield from self.pages("files",{"q":"trashed=false","fields":fields,"pageSize":100,
                                           "corpora":"user","includeItemsFromAllDrives":"true",
                                           "supportsAllDrives":"true"},"files")
            return
        if not re.fullmatch(r"[\w-]{1,160}",folder):
            raise ValueError("Invalid Google folder ID.")
        meta=self.get("files/"+quote(folder,safe=""),{"fields":"id,mimeType,driveId","supportsAllDrives":"true"})
        if meta.get("mimeType")!=FOLDER:
            raise ValueError("A mapped Drive source must be an accessible folder.")
        queue=[folder]
        visited=set()
        while queue:
            parent=queue.pop(0)
            if parent in visited:
                continue
            if len(visited)>=100:
                raise ValueError("Mapped Drive tree exceeds 100 folders.")
            visited.add(parent)
            params={"q":f"'{parent}' in parents and trashed=false","fields":fields,
                    "pageSize":100,"supportsAllDrives":"true","includeItemsFromAllDrives":"true"}
            if meta.get("driveId"):
                params.update(corpora="drive",driveId=meta["driveId"])
            for item in self.pages("files",params,"files"):
                if item["mimeType"]==FOLDER:
                    queue.append(item["id"])
                else:
                    yield item

    def content(self,file):
        mime=file["mimeType"]
        path="files/"+quote(file["id"],safe="")
        if mime in EXPORTS:
            raw=self.get(path+"/export",{"mimeType":EXPORTS[mime]},raw=True)
            body=presentation(raw) if mime.endswith(".presentation") else raw.decode("utf-8-sig")
        elif mime.startswith("text/") or file["name"].lower().endswith((".md",".txt",".csv",".tsv")):
            if int(file.get("size",0))>LIMIT:
                raise ValueError("Source exceeds the 1 MiB file limit.")
            raw=self.get(path,{"alt":"media","supportsAllDrives":"true"},raw=True)
            body=raw.decode("utf-8-sig")
        else:
            raise ValueError("Unsupported MIME type or shortcut; map the original if authorized.")
        return body,sha(raw)


def presentation(raw):
    with zipfile.ZipFile(io.BytesIO(raw)) as content:
        slides=[i for i in content.infolist() if re.fullmatch(r"ppt/slides/slide\d+\.xml",i.filename)]
        if len(slides)>150 or sum(i.file_size for i in slides)>2*LIMIT:
            raise ValueError("Exported slide text exceeds extraction limits.")
        slides.sort(key=lambda i:int(re.search(r"(\d+)\.xml$",i.filename)[1]))
        return "\n\n".join("\n".join(n.text or "" for n in ElementTree.fromstring(content.read(i)).iter()
                                      if n.tag=="{http://schemas.openxmlformats.org/drawingml/2006/main}t")
                           for i in slides)
