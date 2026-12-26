"""HTTP API + Arabic RTL operations console (stdlib http.server).

Auth: optional Bearer token (SARFWAZN_TOKEN). The console is read-only
Arabic-first; planning runs through the API/CLI so every number is
reproducible. No endpoint accepts recipient identity or payment data.
"""
import hmac
import json
import time
from urllib.parse import urlsplit
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .worker import process_one

CONSOLE = """<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">
<title>SarfWazn — صرف ووزن: مخطط كلفة التحويلات</title>
<style>body{font-family:system-ui,sans-serif;margin:2rem;background:#f7f5ef;color:#1c1917}
.card{background:#fff;border:1px solid #e5ddcb;border-radius:12px;padding:1rem 1.25rem;margin:1rem 0}
table{border-collapse:collapse}td,th{border:1px solid #e5ddcb;padding:.35rem .7rem}
.badge{background:#92600a;color:#fff;border-radius:999px;padding:.1rem .6rem}</style></head>
<body><h1>SarfWazn صرف ووزن <span class="badge">SARFWAZN</span></h1>
<p>منصة تخطيط وتدقيق كلفة تحويلات المغتربين: الكلفة الكلية (رسم + هامش سعر صرف)،
لا الرسم المعلن وحده، وجدولة الإرسال عبر الزمن بقيود الاستلام الحقيقية.
أداة تخطيط وتحليل فقط — لا تمسك مالًا ولا تحوّله.</p>
<div class="card"><h2>لقطات الأسعار</h2><div id="snaps">…</div></div>
<div class="card"><h2>آخر الخطط</h2><div id="jobs">…</div></div>
<script>
const esc=v=>String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function load(){
 const s=await(await fetch('/api/snapshots')).json();
 document.getElementById('snaps').innerHTML='<table><tr><th>الاسم</th><th>الفترة</th><th>العروض</th></tr>'+
  s.snapshots.map(x=>`<tr><td>${esc(x.name)}</td><td>${esc(x.period)}</td><td>${esc(x.n_offers)}</td></tr>`).join('')+'</table>';
 const j=await(await fetch('/api/jobs')).json();
 document.getElementById('jobs').innerHTML=j.jobs.slice(0,5).map(x=>{
   let r={}; try{r=JSON.parse(x.result||'{}')}catch(e){}
   return `<p>${esc(x.kind)} — ${esc(x.status)}`+(r.sarfwazn_pct?` | كلفة SARFWAZN ‏${r.sarfwazn_pct}٪ | توفير مقابل الشهري $${r.saving_vs_monthly}`:'')+'</p>'}).join('')||'لا خطط بعد';}
load();</script></body></html>"""


def make_handler(store, token=None):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, body, ctype="application/json"):
            data = body if isinstance(body, bytes) else (
                json.dumps(body, ensure_ascii=False).encode()
                if ctype == "application/json" else body.encode())
            self.send_response(code)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(data)

        def _auth_ok(self):
            # 0.5.0: constant-time comparison.
            return token is None or hmac.compare_digest(
                self.headers.get("Authorization") or "",
                f"Bearer {token}")

        @property
        def _route(self):
            # 0.5.0: query strings no longer 404 valid routes.
            return urlsplit(self.path).path

        def do_GET(self):
            if self._route == "/":
                return self._send(200, CONSOLE, "text/html")
            if self._route == "/health":
                return self._send(200, {"status": "ok", "service": "sarfwazn",
                                        "time": time.time()})
            if self._route == "/metrics":
                # 0.5.0: metrics honours the token when one is set
                # (pre-0.5.0 it leaked the job count unauthenticated).
                if not self._auth_ok():
                    return self._send(401, {"error": "unauthorized"})
                jobs = store.list_jobs(1000)
                return self._send(
                    200, f"# sarfwazn jobs\nsarfwazn_jobs_total {len(jobs)}\n",
                    "text/plain")
            if not self._auth_ok():
                return self._send(401, {"error": "unauthorized"})
            if self._route == "/api/snapshots":
                return self._send(200, {"snapshots": store.list_snapshots()})
            if self._route == "/api/jobs":
                return self._send(200, {"jobs": store.list_jobs(20)})
            if self._route.startswith("/api/jobs/"):
                try:
                    job_id = int(self._route.rsplit("/", 1)[1])
                except ValueError:
                    return self._send(400, {"error": "job_id: must be a "
                                            "whole number", "field": "job_id"})
                job = store.job(job_id)
                return self._send(200 if job else 404,
                                  job or {"error": "not found"})
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            if not self._auth_ok():
                return self._send(401, {"error": "unauthorized"})
            try:
                length = int(self.headers.get("Content-Length", 0))
                if length < 0:
                    raise ValueError
            except ValueError:
                return self._send(400, {"error": "Content-Length: must be "
                                        "a non-negative whole number",
                                        "field": "Content-Length"})
            if length > 5_000_000:  # 0.5.0: bounded request body
                # Discard without storing so the 413 reaches the client
                # instead of a reset while it is still sending.
                remaining = length
                while remaining > 0:
                    chunk = self.rfile.read(min(65536, remaining))
                    if not chunk:
                        break
                    remaining -= len(chunk)
                return self._send(413, {"error": "body: exceeds "
                                        "5000000 bytes", "field": "body"})
            try:
                body = json.loads(self.rfile.read(length) or b"{}")
            except (json.JSONDecodeError, UnicodeDecodeError) as exc:
                return self._send(400, {"error": f"body: malformed JSON "
                                        f"({exc})", "field": "body"})
            if not isinstance(body, dict):
                return self._send(400, {"error": "body: must be a JSON "
                                        "object", "field": "body"})
            kinds = {"/api/plan": "plan", "/api/corridors": "corridors",
                     "/api/sdg": "sdg", "/api/regret": "regret",
                     "/api/savings": "savings"}
            if self._route in kinds:
                job_id = store.enqueue(kinds[self._route], body)
                # 0.5.0: run exactly this job, not the oldest queued.
                process_one(store, job_id)
                job = store.job(job_id)
                result = json.loads(job["result"]) if job["result"] else {}
                # 0.4.0: contract refusals are 400 with the field named;
                # other job failures stay 422.
                code = (200 if job["status"] == "done"
                        else 400 if "field" in result else 422)
                return self._send(code, {"job_id": job_id, **result})
            return self._send(404, {"error": "not found"})

    return Handler


def serve(store, host="127.0.0.1", port=8766, token=None):
    server = ThreadingHTTPServer((host, port), make_handler(store, token))
    print(f"SarfWazn console at http://{host}:{port}/")
    server.serve_forever()
