"""0.7.0 snapshot-integrity benchmark over examples/ci-gate fixtures
(94 real 2025Q3 RPW offers, 8 corridors; regressed candidate is the
labelled derived snapshot from 0.6.0). Writes docs/snapshot-integrity.json.

Pre-registered bars (declared before the fix, measured live on 0.6.0):
  B1 mixed-period candidate (regressed rows + baseline rows relabelled
     2025_2Q appended, as when a new quarter is appended to the old CSV
     instead of replacing it) must NOT pass the gate -- refused by name.
     0.6.0: passed=True, mean SmaRT 2.545 -> 2.272 (old cheap rows merged
     into the same corridors hid the SAU-YEM +3pp regression).
  B2 candidate with fee200=nan on SAU-YEM rows must be refused at load,
     naming row and field. 0.6.0: gate passed=True with mean NaN
     (every NaN comparison is False, so no violation ever fired).
  B3 appended corrupt row (fee200=-1000, margin=-0.5, totals -550/-250)
     must be refused at load. 0.6.0: it became the cheapest offer in
     the snapshot at -50.0% modelled cost.
  B4 controls unchanged: shipped examples still load (5,758 + 94x3),
     gate pass/regressed decisions and mean SmaRT identical to 0.6.0.
Legacy column below is the 0.6.0 measurement; the rest is measured on
whatever version runs this script.
"""
import csv, json, pathlib, subprocess, sys, tempfile
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from sarfwazn.curve import cheapest
from sarfwazn.gate import compare_snapshots
from sarfwazn.ingest import dedupe, load_csv

FIX = ROOT / "examples" / "ci-gate"

def rows(name):
    with open(FIX / name, newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))

def write(tmp, name, data):
    path = pathlib.Path(tmp) / name
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(data[0]))
        w.writeheader(); w.writerows(data)
    return str(path)

def attempt(fn):
    try:
        return {"outcome": "accepted", "detail": fn()}
    except Exception as exc:  # refusal must be by name, never a crash type
        return {"outcome": "refused", "detail": f"{type(exc).__name__}: {exc}"}

base_rows, regr_rows = rows("baseline.csv"), rows("candidate-regressed.csv")
with tempfile.TemporaryDirectory() as tmp:
    mixed = write(tmp, "mixed.csv", regr_rows +
                  [dict(r, period="2025_2Q") for r in base_rows])
    nan_rows = [dict(r, fee200="nan") if r["source_code"] == "SAU"
                and r["dest_code"] == "YEM" else r for r in regr_rows]
    nan_csv = write(tmp, "nan.csv", nan_rows)
    corrupt = dict(base_rows[0], firm="CorruptCheap", fee200="-1000",
                   fee500="-1000", margin="-0.5",
                   total_pct_200="-550", total_pct_500="-250")
    corrupt_csv = write(tmp, "corrupt.csv", regr_rows + [corrupt])

    def gate_on(path):
        r = compare_snapshots(dedupe(load_csv(str(FIX / "baseline.csv"))),
                              dedupe(load_csv(path)))
        mean = r["mean_smart_candidate_pct"]
        return {"passed": r["passed"],
                "mean_smart_candidate_pct": mean if mean == mean else "NaN"}

    results = {
        "B1_mixed_period_candidate": attempt(lambda: gate_on(mixed)),
        "B2_nan_candidate": attempt(lambda: gate_on(nan_csv)),
        "B3_corrupt_cheap_row": attempt(lambda: {
            "cheapest_firm": cheapest(load_csv(corrupt_csv), 200).firm,
            "cheapest_cost_pct": round(
                cheapest(load_csv(corrupt_csv), 200).cost_pct(200), 3)}),
    }
    cli = {}
    for label, cand in (("mixed", mixed), ("nan", nan_csv)):
        r = subprocess.run(
            [sys.executable, "-m", "sarfwazn", "gate", "--baseline",
             "examples/ci-gate/baseline.csv", "--candidate", cand],
            cwd=ROOT, env={"PYTHONPATH": "src", "PATH": "/usr/bin:/bin"},
            capture_output=True, text=True)
        cli[label] = {"exit": r.returncode,
                      "output": (r.stdout + r.stderr).strip().splitlines()[-1]
                      if (r.stdout + r.stderr).strip() else ""}

controls = {
    "offers_2025q3_rows": len(load_csv(str(ROOT / "examples/offers_2025q3.csv"))),
    "gate_pass": gate_on(str(FIX / "candidate-pass.csv")),
    "gate_regressed": gate_on(str(FIX / "candidate-regressed.csv")),
}
out = {
    "legacy_0_6_0_measured_live": {
        "B1_mixed_period_candidate": {"passed": True,
            "mean_smart_candidate_pct": 2.272},
        "B2_nan_candidate": {"passed": True,
            "mean_smart_candidate_pct": "NaN"},
        "B3_corrupt_cheap_row": {"cheapest_firm": "CorruptCheap",
            "cheapest_cost_pct": -50.0}},
    "fixture": "94 real 2025Q3 RPW offers, 8 corridors (examples/ci-gate)",
    "results": results, "cli": cli, "controls": controls,
}
(ROOT / "docs" / "snapshot-integrity.json").write_text(
    json.dumps(out, indent=2, allow_nan=False) + "\n")
for k, v in results.items():
    print(k, "->", v["outcome"], "|", v["detail"])
print("cli exits:", {k: v["exit"] for k, v in cli.items()})
print("controls:", json.dumps(controls))
