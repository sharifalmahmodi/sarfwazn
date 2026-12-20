#!/usr/bin/env python3
"""Load numbers: plan throughput + API POST rate on the example snapshot."""
import json, sys, threading, time, urllib.request
sys.path.insert(0, "src")
from http.server import ThreadingHTTPServer
from sarfwazn.domain import Constraints
from sarfwazn.ingest import dedupe, load_csv
from sarfwazn.sarfwazn import plan_schedule
from sarfwazn.server import make_handler
from sarfwazn.store import Store

offers = dedupe(load_csv("examples/offers_2025q3.csv"))
yemen = [o for o in offers if o.corridor == "SAU-YEM"]
start = time.time()
for _ in range(2000):
    plan_schedule([200] * 12, yemen, constraints=Constraints(pickup_methods=("Cash",)))
plan_rate = 2000 / (time.time() - start)

store = Store(":memory:"); store.add_snapshot("load", offers)
server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store))
threading.Thread(target=server.serve_forever, daemon=True).start()
port = server.server_address[1]
start = time.time(); n = 300
for _ in range(n):
    req = urllib.request.Request(f"http://127.0.0.1:{port}/api/plan", method="POST",
        data=json.dumps({"corridor": "SAU-YEM", "needs": [200] * 12}).encode(),
        headers={"Content-Type": "application/json"})
    urllib.request.urlopen(req).read()
api_rate = n / (time.time() - start)
server.shutdown()
print(json.dumps({"plans_per_second": round(plan_rate, 1),
                  "api_plan_posts_per_second": round(api_rate, 1),
                  "snapshot_offers": len(offers)}, indent=2))
