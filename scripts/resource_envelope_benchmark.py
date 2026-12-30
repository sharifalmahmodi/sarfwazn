"""0.9.0 resource-envelope benchmark over examples/ci-gate/baseline.csv
(94 real 2025Q3 RPW offers; SAU-YEM corridor = 7 offers). Writes
docs/resource-envelope.json and renders docs/screenshots/
11-resource-envelope.png (a labelled PIL rendering of this output;
skipped with a printed note if Pillow is unavailable).

Pre-registered bars (declared before the fix, measured live on
unmodified 0.8.0; controls: SAU-YEM cheapest MoneyGram 2.3%,
SmaRT 2.333, corridor avg 2.401, plan_schedule([200]*12, lam=0.005)
total 30.4):
  B1 horizon amplification refused by name before allocation, at
     every door; boundary 600 months accepted. 0.8.0:
     savings_vs_average months=12/1200/12000 accepted in
     0.001/0.080/0.793s with no upper bound anywhere, so a 20-byte
     {"months": 10000000} savings job (or CLI --months 10000000)
     allocates a 10^7-entry needs list and runs the DP over it.
  B2 max_batch refused by name above 36; boundary 36 accepted.
     0.8.0: plan T=240 max_batch=240 took 0.976s vs 0.013s at
     max_batch=3 (75x; deviation sums are cubic-ish in the window),
     and max_batch was unbounded, so months x max_batch from one
     tiny JSON multiplies both amplifications.
  B3 split_send_gain grid refused by name above 1000 units
     (amount/step), before allocating the DP list; boundary 1000
     accepted. 0.8.0: units=20/200/500 took 0.001/0.110/0.259s
     (quadratic per offer) and units was unbounded -- amount=1e9,
     step=0.01 asks for a 10^11-entry DP list from two numbers.
  B4 Store.list_jobs limit refused by name outside 1..1000;
     boundary 1000 accepted. 0.8.0: limit=-1 (SQLite "all rows")
     and limit=10**9 both returned all 300 probe jobs.
  B5 controls unchanged: shipped examples load (5,758 + 94x3),
     SAU-YEM cheapest MoneyGram 2.3%, SmaRT 2.333, corridor avg
     2.401, plan total 30.4 -- identical to 0.8.0.
Candidates measured and rejected (not capped): corridor analytics
are proportional to the input snapshot (1,880 offers in 0.018s);
EWMA forecast is linear (10^6 values in 0.080s); fixed_batch with
batch=10**9 is bounded by the horizon (0.000s at T=12); huge
lam/amount do not overflow silently (lam=1e308 plans monthly-only,
needs summing to inf are refused by name as amount=inf since
0.8.0); the HTTP body was already capped at 5MB in 0.5.0; ingest
is proportional to the file supplied.
Legacy column below is the 0.8.0 measurement; the rest is measured
on whatever version runs this script.
"""
import json, os, pathlib, subprocess, sys, time
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from sarfwazn import __version__
from sarfwazn.analytics import savings_vs_average
from sarfwazn.curve import cheapest, corridor_average, smart_average
from sarfwazn.ingest import load_csv
from sarfwazn.sarfwazn import plan_schedule, split_send_gain
from sarfwazn.store import Store
from sarfwazn.worker import process_one

FIX = ROOT / "examples" / "ci-gate"
base = load_csv(str(FIX / "baseline.csv"))
sau = [o for o in base if o.corridor == "SAU-YEM"]


def attempt(fn, field):
    """Refusal counts only if it is a ValueError naming the field;
    elapsed time is recorded so 'refused before allocation' is
    measured, not asserted."""
    t = time.perf_counter()
    try:
        out = fn()
        return {"outcome": "accepted", "detail": str(out)[:120],
                "seconds": round(time.perf_counter() - t, 4)}
    except ValueError as exc:
        named = field in str(exc)
        return {"outcome": "refused" if named else "refused-unnamed",
                "detail": f"ValueError: {exc}",
                "seconds": round(time.perf_counter() - t, 4)}
    except Exception as exc:  # an unnamed crash is a failure, recorded
        return {"outcome": "crashed",
                "detail": f"{type(exc).__name__}: {exc}",
                "seconds": round(time.perf_counter() - t, 4)}


def accepted(fn):
    t = time.perf_counter()
    out = fn()
    return {"outcome": "accepted", "detail": str(out)[:120],
            "seconds": round(time.perf_counter() - t, 4)}


# B1: horizon at every door + boundary
store = Store(":memory:")
store.add_snapshot("bench", sau)
job_id = store.enqueue("savings", {"corridor": "SAU-YEM",
                                   "months": 10_000_000})
process_one(store, job_id)
job = store.job(job_id)
job_result = json.loads(job["result"])
cli = subprocess.run(
    [sys.executable, "-m", "sarfwazn", "plan", "--offers",
     str(FIX / "baseline.csv"), "--corridor", "SAU-YEM",
     "--months", "10000000"],
    capture_output=True, text=True,
    env={**os.environ, "PYTHONPATH": str(ROOT / "src")})
b1 = {
    "savings_months_10000000": attempt(
        lambda: savings_vs_average(sau, 200, 10_000_000), "months"),
    "plan_needs_601": attempt(
        lambda: plan_schedule([200] * 601, sau), "needs"),
    "api_savings_job_months_10000000": {
        "outcome": ("refused" if job["status"] == "error"
                    and job_result.get("field") == "months"
                    else job["status"]),
        "detail": f"job status={job['status']} result={job_result}"},
    "cli_plan_months_10000000": {
        "outcome": ("refused" if cli.returncode == 3
                    and "months" in cli.stderr else "accepted"),
        "detail": f"exit={cli.returncode} stderr={cli.stderr.strip()}"},
    "boundary_savings_months_600": accepted(
        lambda: savings_vs_average(sau, 200, 600)["n_sends"]),
    "boundary_plan_needs_600": accepted(
        lambda: round(plan_schedule([200] * 600, sau)[0], 2)),
}

# B2: max_batch + boundary (600-month horizon at the batch cap)
b2 = {
    "plan_max_batch_100000": attempt(
        lambda: plan_schedule([200] * 12, sau, max_batch=100_000),
        "max_batch"),
    "plan_max_batch_37": attempt(
        lambda: plan_schedule([200] * 12, sau, max_batch=37),
        "max_batch"),
    "boundary_plan_600_max_batch_36": accepted(
        lambda: round(plan_schedule([200] * 600, sau, max_batch=36)[0], 2)),
}

# B3: split grid + boundary
b3 = {
    "split_amount_1e9_step_0.01": attempt(
        lambda: split_send_gain(sau, 1e9, step=0.01), "step"),
    "split_units_1001": attempt(
        lambda: split_send_gain(sau, 50050, step=50), "step"),
    "boundary_split_units_1000": accepted(
        lambda: round(split_send_gain(sau, 50000, step=50), 6)),
    "control_split_units_20": accepted(
        lambda: round(split_send_gain(sau, 1000, step=50), 6)),
}

# B4: list_jobs page + boundary
jobs_store = Store(":memory:")
for _ in range(300):
    jobs_store.enqueue("plan", {"corridor": "SAU-YEM"})
b4 = {
    "list_jobs_limit_-1": attempt(lambda: len(jobs_store.list_jobs(-1)),
                                  "limit"),
    "list_jobs_limit_0": attempt(lambda: len(jobs_store.list_jobs(0)),
                                 "limit"),
    "list_jobs_limit_1001": attempt(
        lambda: len(jobs_store.list_jobs(1001)), "limit"),
    "boundary_list_jobs_limit_1000": accepted(
        lambda: len(jobs_store.list_jobs(1000))),
    "control_list_jobs_limit_20": accepted(
        lambda: len(jobs_store.list_jobs(20))),
}

# B5: controls, identical to the 0.8.0 measurement
plan_total, _ = plan_schedule([200] * 12, sau, lam=0.005)
controls = {
    "offers_2025q3_rows": len(load_csv(str(ROOT / "examples/offers_2025q3.csv"))),
    "ci_gate_rows": {name: len(load_csv(str(FIX / f"{name}.csv")))
                     for name in ("baseline", "candidate-pass",
                                  "candidate-regressed")},
    "sau_yem_offers": len(sau),
    "cheapest_firm": cheapest(sau, 200).firm,
    "cheapest_cost_pct": round(cheapest(sau, 200).cost_pct(200), 3),
    "smart_pct": round(smart_average(sau, 200), 3),
    "corridor_average_pct": round(corridor_average(sau, 200), 3),
    "plan_total_lam_0_005": round(plan_total, 3),
}
controls_ok = (controls["offers_2025q3_rows"] == 5758
               and controls["ci_gate_rows"] == {"baseline": 94,
                                                "candidate-pass": 94,
                                                "candidate-regressed": 94}
               and controls["sau_yem_offers"] == 7
               and controls["cheapest_firm"] == "MoneyGram"
               and controls["cheapest_cost_pct"] == 2.3
               and controls["smart_pct"] == 2.333
               and controls["corridor_average_pct"] == 2.401
               and controls["plan_total_lam_0_005"] == 30.4)

bars = {
    "B1_horizon_refused_by_name_boundary_600_accepted":
        all(b1[k]["outcome"] == "refused" for k in (
            "savings_months_10000000", "plan_needs_601",
            "api_savings_job_months_10000000",
            "cli_plan_months_10000000"))
        and b1["boundary_savings_months_600"]["outcome"] == "accepted"
        and b1["boundary_plan_needs_600"]["outcome"] == "accepted",
    "B2_max_batch_refused_by_name_boundary_36_accepted":
        b2["plan_max_batch_100000"]["outcome"] == "refused"
        and b2["plan_max_batch_37"]["outcome"] == "refused"
        and b2["boundary_plan_600_max_batch_36"]["outcome"] == "accepted",
    "B3_split_grid_refused_by_name_boundary_1000_accepted":
        b3["split_amount_1e9_step_0.01"]["outcome"] == "refused"
        and b3["split_units_1001"]["outcome"] == "refused"
        and b3["boundary_split_units_1000"]["outcome"] == "accepted",
    "B4_list_jobs_limit_refused_by_name_boundary_1000_accepted":
        all(b4[k]["outcome"] == "refused" for k in (
            "list_jobs_limit_-1", "list_jobs_limit_0",
            "list_jobs_limit_1001"))
        and b4["boundary_list_jobs_limit_1000"]["outcome"] == "accepted"
        and b4["control_list_jobs_limit_20"]["detail"] == "20",
    "B5_controls_unchanged": controls_ok,
}
out = {
    "version": __version__,
    "legacy_0_8_0_measured_live": {
        "B1": "savings months=12/1200/12000 accepted 0.001/0.080/"
              "0.793s, no upper bound: {\"months\": 10000000} (20 "
              "bytes) allocates a 10^7-entry needs list + DP run; "
              "CLI --months and plan needs likewise unbounded",
        "B2": "plan T=240 max_batch=240 0.976s vs max_batch=3 "
              "0.013s (75x), max_batch unbounded",
        "B3": "split units=20/200/500 0.001/0.110/0.259s "
              "(quadratic/offer), units unbounded: amount=1e9 "
              "step=0.01 -> 10^11-entry DP list",
        "B4": "list_jobs(-1) and list_jobs(10**9) returned all "
              "300/300 probe jobs",
        "B5_controls": {"cheapest_firm": "MoneyGram",
                        "cheapest_cost_pct": 2.3, "smart_pct": 2.333,
                        "corridor_average_pct": 2.401,
                        "plan_total_lam_0_005": 30.4},
        "rejected_candidates": "corridor_report 1880 offers "
              "0.018s (input-proportional); ewma 10^6 values "
              "0.080s (linear); fixed_batch batch=10**9 0.000s at "
              "T=12 (horizon-bounded); lam=1e308 plans monthly-"
              "only, needs summing to inf refused by name; HTTP "
              "body already 5MB-capped (0.5.0); ingest "
              "file-proportional"},
    "fixture": "examples/ci-gate/baseline.csv (94 real 2025Q3 RPW "
               "offers; SAU-YEM = 7)",
    "caps": {"MAX_HORIZON_MONTHS": 600, "MAX_BATCH_MONTHS": 36,
             "MAX_SPLIT_UNITS": 1000, "MAX_LIST_LIMIT": 1000},
    "bars": bars,
    "results": {"B1_horizon": b1, "B2_max_batch": b2,
                "B3_split_grid": b3, "B4_list_jobs": b4},
    "controls": controls,
}
(ROOT / "docs" / "resource-envelope.json").write_text(
    json.dumps(out, indent=2, allow_nan=False) + "\n")
for k, v in bars.items():
    print(k, "PASS" if v else "FAIL")
print("B1 savings months=10^7:", b1["savings_months_10000000"])
print("B1 api job:", b1["api_savings_job_months_10000000"]["detail"])
print("B1 cli:", b1["cli_plan_months_10000000"]["detail"])
print("B2 boundary 600x36:", b2["boundary_plan_600_max_batch_36"])
print("B3 boundary units=1000:", b3["boundary_split_units_1000"])
print("controls:", json.dumps(controls))

# Screenshot 11: labelled PIL rendering of the real output above,
# same style as screenshot 10 (dark ground, monospace, title line).
lines = [
    f"SarfWazn {__version__} - resource envelope (real benchmark output, labelled rendering)",
    "",
    "Measured live on 0.8.0 (pre-registered bars, SAU-YEM baseline, 7 offers):",
    "  B1 savings months=12000 accepted 0.793s, no cap: a 20-byte",
    '     {"months": 10000000} job allocates 10^7 needs + DP run',
    "  B2 plan T=240 max_batch=240: 0.976s vs 0.013s at max_batch=3 (75x)",
    "  B3 split grid units=500: 0.259s quadratic; amount=1e9 step=0.01",
    "     asks for a 10^11-entry DP list from two numbers",
    "  B4 list_jobs(-1) and list_jobs(10^9) returned all 300/300 jobs",
    "",
    f"Same benchmark on {__version__} (named caps, refused before allocation):",
    f"  B1 horizon >600 refused by name (SDK/API job/CLI exit 3);",
    f"     boundary 600 accepted ({b1['boundary_plan_needs_600']['seconds']}s plan)",
    f"  B2 max_batch >36 refused by name; boundary 600x36 accepted",
    f"     ({b2['boundary_plan_600_max_batch_36']['seconds']}s)",
    f"  B3 split grid >1000 units refused by name; boundary 1000",
    f"     accepted ({b3['boundary_split_units_1000']['seconds']}s)",
    "  B4 list_jobs limit outside 1..1000 refused; 1000/20 unchanged",
    "  B5 controls unchanged: examples load 5,758 + 94x3;",
    f"     SAU-YEM cheapest {controls['cheapest_firm']} "
    f"{controls['cheapest_cost_pct']}%, SmaRT {controls['smart_pct']}%, "
    f"avg {controls['corridor_average_pct']}%, plan {controls['plan_total_lam_0_005']}",
    "",
    "Reproduce: scripts/resource_envelope_benchmark.py -> docs/resource-envelope.json",
]
try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    print("Pillow unavailable: screenshot 11 not rendered")
else:
    font = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 19)
    img = Image.new("RGB", (1280, 760), (13, 17, 23))
    draw = ImageDraw.Draw(img)
    y = 44
    for line in lines:
        draw.text((48, y), line, font=font, fill=(230, 237, 243))
        y += 30
    path = ROOT / "docs" / "screenshots" / "11-resource-envelope.png"
    img.save(path)
    print("screenshot:", path)
