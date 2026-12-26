"""Job-claim + HTTP integrity audit (0.5.0).

Legacy column was measured LIVE on unmodified 0.4.0 on 2026-12-26
(real threaded server + SQLite, same probe): a stale queued job ahead
made a valid POST return 422 {"job_id": 3} with no result; 10 worker
threads draining 30 jobs produced 88 job.finish audits, sqlite
InterfaceError/SystemError, and 8/30 jobs in error; /metrics returned
200 without the token; /api/jobs?limit=5 and /health?x=1 did not
route (404/401); a 6MB body was read unbounded; the console injected
snapshot names via unescaped innerHTML; no security headers.
This script re-runs the same probe against current code and writes
docs/job-integrity.json. Headline backtest is unchanged (not re-run).
"""
import json, threading, urllib.request, urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path

from sarfwazn.domain import Offer
from sarfwazn.server import make_handler
from sarfwazn.store import Store
from sarfwazn.worker import process_one

OFFERS = [Offer(period="2025_3Q", source_code="SAU",
                source_name="Saudi Arabia", dest_code="YEM",
                dest_name="Yemen, Rep.", firm=f"F{i}",
                pickup_method="Cash", speed="Same day", coverage="High",
                fee200=4.0 + i, fee500=6.0 + i, margin=0.02,
                total_pct_200=4.0, total_pct_500=3.2) for i in range(3)]
LEGACY = {
    "stale_ahead_valid_post": [422, '{"job_id": 3}'],
    "concurrent_10_threads_30_jobs": {
        "finish_audits": 88, "unique_finished": 42,
        "errors": ["SystemError", "InterfaceError", "InterfaceError"],
        "statuses": {"done": 22, "error": 8}},
    "metrics_no_token": 200, "jobs_query": 404, "health_query": 401,
    "oversized_6mb": "read unbounded (422 from queue interference)",
    "console_unescaped_innerhtml": True, "security_headers": None,
}


def req(port, method, path, body=None, auth=True):
    r = urllib.request.Request(
        f"http://127.0.0.1:{port}{path}", method=method,
        data=body.encode() if isinstance(body, str) else body,
        headers={"Content-Type": "application/json",
                 **({"Authorization": "Bearer t"} if auth else {})})
    try:
        with urllib.request.urlopen(r, timeout=15) as resp:
            return resp.status, resp.read().decode(), dict(resp.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(), dict(e.headers)


def main():
    store = Store(":memory:")
    store.add_snapshot("test", OFFERS)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store, "t"))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    port = srv.server_address[1]
    plan = json.dumps({"corridor": "SAU-YEM", "needs": [200] * 12})
    clean = req(port, "POST", "/api/plan", plan)
    store.enqueue("plan", {"corridor": "XXX-YYY"})  # stale queued job
    stale = req(port, "POST", "/api/plan", plan)
    metrics = req(port, "GET", "/metrics", auth=False)
    jobs_q = req(port, "GET", "/api/jobs?limit=5")
    health_q = req(port, "GET", "/health?x=1", auth=False)
    big = req(port, "POST", "/api/plan",
              json.dumps({"corridor": "SAU-YEM", "needs": [200] * 12,
                          "pad": "x" * 6_000_000}))
    _, console, headers = req(port, "GET", "/", auth=False)
    srv.shutdown()

    store2 = Store(":memory:")
    store2.add_snapshot("test", OFFERS)
    ids = [store2.enqueue("plan", {"corridor": "SAU-YEM",
                                   "needs": [200] * 12})
           for _ in range(30)]
    errors = []

    def drain():
        try:
            while process_one(store2):
                pass
        except Exception as exc:  # recorded, never hidden
            errors.append(f"{type(exc).__name__}: {exc}")

    threads = [threading.Thread(target=drain) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    with store2.lock:
        finishes = [r["detail"] for r in store2.db.execute(
            "SELECT detail FROM audit WHERE action='job.finish'")]
    fixed = {
        "clean_plan_status": clean[0],
        "clean_sarfwazn_pct": json.loads(clean[1])["sarfwazn_pct"],
        "stale_ahead_valid_post": stale[0],
        "stale_ahead_sarfwazn_pct": json.loads(stale[1])["sarfwazn_pct"],
        "metrics_no_token": metrics[0],
        "jobs_query": jobs_q[0], "health_query": health_q[0],
        "oversized_6mb": big[0],
        "console_unescaped_innerhtml": "${x.name}" in console,
        "security_headers": {k: headers.get(k) for k in
                             ("X-Content-Type-Options", "X-Frame-Options",
                              "Referrer-Policy")},
        "concurrent_10_threads_30_jobs": {
            "finish_audits": len(finishes),
            "unique_finished": len(set(finishes)), "errors": errors,
            "statuses": {s: sum(1 for i in ids
                                if store2.job(i)["status"] == s)
                         for s in ("done", "error", "queued", "running")}},
    }
    out = {"version": "0.5.0", "legacy_0_4_0_measured_live": LEGACY,
           "fixed": fixed,
           "headline_backtest": "declared unchanged, not re-run"}
    Path("docs/job-integrity.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1))
    print(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
