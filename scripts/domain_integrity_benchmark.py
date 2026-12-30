"""0.8.0 domain-integrity benchmark over examples/ci-gate/baseline.csv
(94 real 2025Q3 RPW offers; SAU-YEM corridor = 7 offers). Writes
docs/domain-integrity.json and renders docs/screenshots/
10-domain-integrity.png (a labelled PIL rendering of this output;
skipped with a printed note if Pillow is unavailable).

Pre-registered bars (declared before the fix, measured live on
unmodified 0.7.0; controls: SAU-YEM cheapest MoneyGram 2.3%,
SmaRT 2.333, corridor avg 2.401, plan_schedule([200]*12, lam=0.005)
total 30.4):
  B1 corrupt Offer grid refused by field name at construction.
     0.7.0: direct construction / dataclasses.replace bypassed the
     0.7.0 file-door validation -- fee200=nan/inf constructed and
     corridor_average returned NaN silently; fee200=True became the
     cheapest offer at 0.5% (SmaRT 1.7); fee200="4.0" crashed with
     an unnamed TypeError in cost(); margin=1.5 constructed
     (corridor avg 21.14); fee200=fee500=-1000, margin=-0.5,
     totals -50 constructed, became cheapest at -50.0% (SmaRT
     -15.133, corridor avg -4.149) and plan_schedule chose it for a
     -1200.0 total; total_pct_200=999, firm="", period="",
     margin500=nan all constructed silently.
  B2 corrupt Constraints grid refused by name; valid constraints
     unchanged. 0.7.0: max_speed_days=nan silently unconstrained
     (speed > nan is False), max_speed_days=-1 silently excluded
     every offer (cheapest None), pickup_methods="Cash" worked by
     substring accident, max_speed_days="1" crashed unnamed.
  B3 amount grid refused by name in fee/margin_at/cost. 0.7.0:
     cost(nan) -> nan, cost(inf) -> nan, cost(True) priced a USD 1
     send, cost("200") crashed with an unnamed TypeError.
  B4 controls unchanged: shipped examples load (5,758 + 94x3),
     SAU-YEM cheapest MoneyGram 2.3%, SmaRT 2.333, corridor avg
     2.401, plan total 30.4 -- identical to 0.7.0.
Legacy column below is the 0.7.0 measurement; the rest is measured
on whatever version runs this script.
"""
import json, math, pathlib, sys
from dataclasses import replace
ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from sarfwazn import __version__
from sarfwazn.curve import cheapest, corridor_average, smart_average
from sarfwazn.domain import Constraints
from sarfwazn.ingest import load_csv
from sarfwazn.sarfwazn import plan_schedule

FIX = ROOT / "examples" / "ci-gate"
base = load_csv(str(FIX / "baseline.csv"))
sau = [o for o in base if o.corridor == "SAU-YEM"]
good = sau[0]


def attempt(fn, field):
    """Refusal counts only if it is a ValueError naming the field."""
    try:
        fn()
        return {"outcome": "accepted", "detail": "constructed/priced"}
    except ValueError as exc:
        named = field in str(exc)
        return {"outcome": "refused" if named else "refused-unnamed",
                "detail": f"ValueError: {exc}"}
    except Exception as exc:  # an unnamed crash is a failure, recorded
        return {"outcome": "crashed", "detail": f"{type(exc).__name__}: {exc}"}


# B1: corrupt Offer grid (dataclasses.replace = SDK construction door)
offer_grid = [
    ("fee200=nan", {"fee200": float("nan")}, "fee200"),
    ("fee200=inf", {"fee200": float("inf")}, "fee200"),
    ("fee200=True", {"fee200": True}, "fee200"),
    ('fee200="4.0"', {"fee200": "4.0"}, "fee200"),
    ("margin=1.5", {"margin": 1.5}, "margin"),
    ("margin500=nan", {"margin500": float("nan")}, "margin500"),
    ("total_pct_200=999", {"total_pct_200": 999}, "total_pct_200"),
    ('firm=""', {"firm": ""}, "firm"),
    ('period=""', {"period": ""}, "period"),
    ("corrupt_cheap_fee-1000_margin-0.5_totals-50",
     {"firm": "CorruptCo", "fee200": -1000, "fee500": -1000,
      "margin": -0.5, "total_pct_200": -50, "total_pct_500": -50},
     "total_pct_200"),
    ("plausible_totals_impossible_modelled_cost",
     {"fee200": -1000, "fee500": -1000, "margin": -0.5},
     "modelled cost_pct(200)"),
]
b1 = {label: attempt(lambda c=changes: replace(good, **c), field)
      for label, changes, field in offer_grid}

# B2: corrupt Constraints grid + valid constraints unchanged
constraints_grid = [
    ('pickup_methods="Cash"', {"pickup_methods": "Cash"}, "pickup_methods"),
    ('firm_types="Bank"', {"firm_types": "Bank"}, "firm_types"),
    ('exclude_firms="X"', {"exclude_firms": "X"}, "exclude_firms"),
    ("pickup_methods=('Cash','')", {"pickup_methods": ("Cash", "")},
     "pickup_methods"),
    ("max_speed_days=nan", {"max_speed_days": float("nan")},
     "max_speed_days"),
    ("max_speed_days=-1", {"max_speed_days": -1}, "max_speed_days"),
    ("max_speed_days=-inf", {"max_speed_days": float("-inf")},
     "max_speed_days"),
    ('max_speed_days="1"', {"max_speed_days": "1"}, "max_speed_days"),
    ("max_speed_days=True", {"max_speed_days": True}, "max_speed_days"),
    ('min_coverage="Medium"', {"min_coverage": "Medium"}, "min_coverage"),
    ("min_coverage=1", {"min_coverage": 1}, "min_coverage"),
]
b2 = {label: attempt(lambda kw=kwargs: Constraints(**kw), field)
      for label, kwargs, field in constraints_grid}
valid = Constraints(pickup_methods=["Cash"], max_speed_days=1,
                    min_coverage="high")
valid_constraints = {
    "pickup_methods_list_normalised": list(valid.pickup_methods),
    "max_speed_days": valid.max_speed_days,
    "min_coverage_case_normalised": valid.min_coverage,
    "default_describe": Constraints().describe(),
    "zero_speed_kept": Constraints(max_speed_days=0).max_speed_days,
    "inf_speed_kept": math.isinf(Constraints().max_speed_days),
}
valid_ok = (valid.pickup_methods == ("Cash",) and valid.max_speed_days == 1
            and valid.min_coverage == "High"
            and Constraints().describe() == "unconstrained"
            and Constraints(max_speed_days=0).max_speed_days == 0
            and math.isinf(Constraints().max_speed_days))

# B3: amount grid across fee/margin_at/cost
amount_grid = [("nan", float("nan")), ("inf", float("inf")),
               ("-inf", float("-inf")), ("True", True), ('"200"', "200"),
               ("0", 0), ("-200", -200), ("None", None)]
b3 = {}
for label, amount in amount_grid:
    b3[label] = {fn: attempt(lambda f=fn, a=amount: getattr(good, f)(a),
                             "amount")
                 for fn in ("fee", "margin_at", "cost")}

# B4: controls, identical to the 0.7.0 measurement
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
    "B1_corrupt_offer_grid_refused_by_name":
        all(v["outcome"] == "refused" for v in b1.values()),
    "B2_corrupt_constraints_refused_valid_unchanged":
        all(v["outcome"] == "refused" for v in b2.values()) and valid_ok,
    "B3_amount_grid_refused_by_name":
        all(r["outcome"] == "refused" for v in b3.values()
            for r in v.values()),
    "B4_controls_unchanged": controls_ok,
}
out = {
    "version": __version__,
    "legacy_0_7_0_measured_live": {
        "B1": "fee200=nan/inf constructed, corridor avg NaN; "
              "fee200=True cheapest at 0.5% (SmaRT 1.7); "
              'fee200="4.0" unnamed TypeError; margin=1.5 constructed '
              "(avg 21.14); corrupt fee-1000/margin-0.5/totals-50 "
              "cheapest at -50.0% (SmaRT -15.133, avg -4.149, plan "
              "total -1200.0); total_pct_200=999, firm='', period='', "
              "margin500=nan constructed",
        "B2": "max_speed_days=nan silently unconstrained; "
              "max_speed_days=-1 excluded everything (cheapest None); "
              'pickup_methods="Cash" substring accident; '
              'max_speed_days="1" unnamed TypeError',
        "B3": "cost(nan)=nan, cost(inf)=nan, cost(True) priced USD 1, "
              'cost("200") unnamed TypeError',
        "B4_controls": {"cheapest_firm": "MoneyGram",
                        "cheapest_cost_pct": 2.3, "smart_pct": 2.333,
                        "corridor_average_pct": 2.401,
                        "plan_total_lam_0_005": 30.4}},
    "fixture": "examples/ci-gate/baseline.csv (94 real 2025Q3 RPW "
               "offers; SAU-YEM = 7)",
    "bars": bars,
    "results": {"B1_offer_grid": b1, "B2_constraints_grid": b2,
                "B2_valid_constraints": valid_constraints,
                "B3_amount_grid": b3},
    "controls": controls,
}
(ROOT / "docs" / "domain-integrity.json").write_text(
    json.dumps(out, indent=2, allow_nan=False) + "\n")
for k, v in bars.items():
    print(k, "PASS" if v else "FAIL")
print(f"B1 refused {sum(v['outcome'] == 'refused' for v in b1.values())}"
      f"/{len(b1)}; B2 refused "
      f"{sum(v['outcome'] == 'refused' for v in b2.values())}/{len(b2)}; "
      f"B3 refused {sum(r['outcome'] == 'refused' for v in b3.values() for r in v.values())}"
      f"/{sum(len(v) for v in b3.values())}")
print("controls:", json.dumps(controls))

# Screenshot 10: labelled PIL rendering of the real output above,
# same style as screenshot 09 (dark ground, monospace, title line).
lines = [
    f"SarfWazn {__version__} - domain integrity (real benchmark output, labelled rendering)",
    "",
    "Measured live on 0.7.0 (pre-registered bars, SAU-YEM baseline, 7 offers):",
    "  B1 direct Offer construction bypassed file-door validation:",
    "     fee200=nan -> corridor avg NaN; fee200=True cheapest at 0.5%;",
    '     fee200="4.0" unnamed TypeError; margin=1.5 -> avg 21.14;',
    "     corrupt fee-1000/margin-0.5 cheapest at -50.0%, plan -1200.0",
    "  B2 Constraints(max_speed_days=nan) silently unconstrained;",
    '     max_speed_days=-1 excluded all; pickup_methods="Cash" by substring',
    "  B3 cost(nan)=nan, cost(inf)=nan, cost(True) priced USD 1",
    "",
    f"Same benchmark on {__version__}:",
    f"  B1 corrupt Offer grid refused by field name at construction: "
    f"{sum(v['outcome'] == 'refused' for v in b1.values())}/{len(b1)}",
    f"  B2 corrupt Constraints grid refused by name: "
    f"{sum(v['outcome'] == 'refused' for v in b2.values())}/{len(b2)}"
    "  (valid constraints unchanged)",
    f"  B3 amount grid refused by name (fee/margin_at/cost): "
    f"{sum(r['outcome'] == 'refused' for v in b3.values() for r in v.values())}"
    f"/{sum(len(v) for v in b3.values())}",
    "  B4 controls unchanged: examples load 5,758 + 94x3;",
    f"     SAU-YEM cheapest {controls['cheapest_firm']} "
    f"{controls['cheapest_cost_pct']}%, SmaRT {controls['smart_pct']}%, "
    f"avg {controls['corridor_average_pct']}%, plan {controls['plan_total_lam_0_005']}",
    "",
    "Reproduce: scripts/domain_integrity_benchmark.py -> docs/domain-integrity.json",
]
try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    print("Pillow unavailable: screenshot 10 not rendered")
else:
    font = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 19)
    img = Image.new("RGB", (1280, 760), (13, 17, 23))
    draw = ImageDraw.Draw(img)
    y = 44
    for line in lines:
        draw.text((48, y), line, font=font, fill=(230, 237, 243))
        y += 30
    path = ROOT / "docs" / "screenshots" / "10-domain-integrity.png"
    img.save(path)
    print("screenshot:", path)
