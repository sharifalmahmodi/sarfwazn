"""0.6.0 CI corridor-cost gate benchmark over examples/ci-gate fixtures
(real 2025Q3 RPW rows for 8 corridors; regressed candidate is a labelled
derived snapshot: SAU-YEM margin +3pp, other corridors -0.1pp).
Writes docs/ci-gate.json. Legacy column: measured live on 0.5.0 before
the fix (gate invalid choice exit 2, no action.yml, sdg exit 0)."""
import json, pathlib, subprocess, sys
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from sarfwazn.gate import compare_snapshots
from sarfwazn.ingest import dedupe, load_csv

def load(name):
    return dedupe(load_csv(str(ROOT / "examples/ci-gate" / name)))

passing = compare_snapshots(load("baseline.csv"), load("candidate-pass.csv"))
regressed = compare_snapshots(load("baseline.csv"), load("candidate-regressed.csv"))
cli = {}
for label, cand in (("pass", "candidate-pass.csv"), ("regressed", "candidate-regressed.csv")):
    r = subprocess.run([sys.executable, "-m", "sarfwazn", "gate", "--baseline",
                        "examples/ci-gate/baseline.csv", "--candidate",
                        f"examples/ci-gate/{cand}"], cwd=ROOT,
                       env={"PYTHONPATH": "src", "PATH": "/usr/bin:/bin"},
                       capture_output=True, text=True)
    cli[label] = {"exit": r.returncode, "output": r.stdout.strip()}
out = {
  "legacy_0_5_0_measured_live": {"gate": "invalid choice, exit 2",
    "action_yml": "absent", "sdg_exit_on_snapshot": 0},
  "fixture": "94 real 2025Q3 RPW offers, 8 corridors; regressed = derived SAU-YEM margin +3pp, others -0.1pp (labelled)",
  "passing": passing, "regressed": regressed, "cli": cli,
}
(ROOT / "docs/ci-gate.json").write_text(json.dumps(out, indent=2) + "\n")
print(json.dumps({"passing_passed": passing["passed"],
                  "regressed_violations": regressed["violations"],
                  "cli_exits": {k: v["exit"] for k, v in cli.items()}}, indent=2))
