import json
import os
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from model import Jobs
from scratch import working_directory
from store import initialize, opened, receipt_list, records


def wait_for(job, timeout=25):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if job.state not in {"starting","streaming","saving"}:
            return job.state
        time.sleep(0.03)
    raise AssertionError("Local generation did not finish in time.")


class LocalModelTests(unittest.TestCase):
    def setUp(self):
        self.folder=working_directory(Path.cwd(),"model-qa-")
        self.root=self.folder.__enter__()
        self.addCleanup(self.folder.__exit__,None,None,None)
        initialize(self.root)

    def test_at05_local_transport_and_no_false_receipt(self):
        class FakeOllama(BaseHTTPRequestHandler):
            def log_message(self,*_):pass
            def do_POST(self):
                data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                mode=data["messages"][-1]["content"]
                self.send_response(500 if mode=="load" else 200)
                self.end_headers()
                if mode=="load":return
                if mode=="cancel":
                    self.wfile.write(b'{"message":{"content":"Partial"}}\n')
                    self.wfile.flush()
                    time.sleep(1)
                    return
                choices={"success":[{"message":{"content":"Synthetic reply"}},{"done":True,"done_reason":"stop"}],
                         "length":[{"message":{"content":"Partial"}},{"done":True,"done_reason":"length"}],
                         "thinking":[{"message":{"thinking":"private reasoning"}},{"done":True,"done_reason":"stop"}],
                         "empty":[{"done":True,"done_reason":"stop"}]}
                for frame in choices[mode]:
                    self.wfile.write(json.dumps(frame).encode()+b"\n")
        server=ThreadingHTTPServer(("127.0.0.1",0),FakeOllama)
        with server:
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                jobs=Jobs(self.root,{"port":server.server_port},model_catalog=lambda _:["synthetic:1"])
                for case,expected in (("load","load_error"),("length","output_limit"),("thinking","thinking_only"),
                                      ("empty","empty"),("cancel","cancelled"),("success","complete")):
                    with self.subTest(case=case):
                        jobs.start({"op":case,"scope":"","prompt":case,"model":"synthetic:1"})
                        job=jobs.lookup(case)
                        if case=="cancel":
                            for _ in range(100):
                                if job.partial:break
                                time.sleep(0.01)
                            job.cancel()
                        self.assertEqual(wait_for(job),expected)
                        self.assertNotIn("private reasoning",job.partial)
                with opened(self.root) as db:
                    self.assertEqual(len(records(db,kind="message")),2)
                    self.assertEqual(len(receipt_list(db)),6)
            finally:
                server.shutdown()
                thread.join(5)

    @unittest.skipUnless(os.environ.get("BB_TEST_OLLAMA"),"Live local Ollama test is opt-in")
    def test_real_ollama(self):
        jobs=Jobs(self.root,{})
        model=os.environ["BB_TEST_OLLAMA"]
        self.assertIn(model,jobs.models()["models"])
        request={"op":"live-test","scope":"","prompt":"Reply with this exact word only: BOLT","model":model}
        jobs.start(request)
        job=jobs.lookup("live-test")
        self.assertEqual(wait_for(job,100),"complete",job.error)
        self.assertIn("BOLT",job.partial)
        with opened(self.root) as db:
            self.assertEqual(len(records(db,kind="message")),2)


if __name__=="__main__":
    unittest.main()
