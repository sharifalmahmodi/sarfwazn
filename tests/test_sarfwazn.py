import itertools
import json
import random
import threading
import urllib.request

import pytest

from sarfwazn.analytics import corridor_report, sdg_summary
from sarfwazn.curve import cheapest, regret_report, smart_average
from sarfwazn.domain import Constraints, Offer
from sarfwazn.forecast import ewma, pick_by_forecast, pick_cheapest_last
from sarfwazn.ingest import (dedupe, load_csv, load_json,
                             offer_from_rpw_row, save_csv)
from sarfwazn.report import arabic_sheet
from sarfwazn.sarfwazn import (fixed_batch_baseline, monthly_baseline,
                               plan_schedule, split_send_gain)
from sarfwazn.server import make_handler
from sarfwazn.store import Store
from sarfwazn.worker import process_all, run_job
from http.server import ThreadingHTTPServer


def offer(firm="A", fee200=4.0, fee500=6.0, margin=0.01, pickup="Cash",
          speed="Less than one hour", firm_type="Money Transfer Operator",
          corridor=("SAU", "YEM")):
    return Offer(period="2025_3Q", source_code=corridor[0], source_name="Saudi Arabia",
                 dest_code=corridor[1], dest_name="Yemen, Rep.", firm=firm,
                 firm_type=firm_type, pickup_method=pickup, speed=speed,
                 coverage="High", fee200=fee200, fee500=fee500, margin=margin,
                 total_pct_200=(fee200 + margin * 200) / 2,
                 total_pct_500=(fee500 + margin * 500) / 5)


OFFERS = [offer("CheapCash", 4, 6, 0.01),
          offer("HiddenMargin", 0.5, 1.0, 0.04),
          offer("BankOnly", 1, 1.5, 0.002, pickup="Bank account",
                firm_type="Bank", speed="3-5 days"),
          offer("SlowCash", 2, 3, 0.005, speed="3-5 days")]


def test_cost_curve_hits_measured_points():
    o = offer(fee200=4, fee500=7, margin=0.02)
    assert o.cost(200) == pytest.approx(4 + 4)
    assert o.cost(500) == pytest.approx(7 + 10)
    assert o.fee(50) >= 0
    with pytest.raises(ValueError):
        o.cost(0)


def test_negative_margin_handled():
    o = offer(fee200=6, fee500=9, margin=-0.01)
    assert o.cost(200) == pytest.approx(4.0)


def test_total_cost_beats_fee_only_trap():
    # HiddenMargin advertises the lowest fee but costs most overall.
    assert cheapest(OFFERS, 200).firm == "BankOnly"
    report = regret_report(OFFERS, 500)
    assert report["fee_only_regret_pp"] > 0
    assert report["cash_premium_pp"] > 0


def test_constraints_filter_pickup_and_speed():
    cash_fast = Constraints(pickup_methods=("Cash",), max_speed_days=1)
    assert cheapest(OFFERS, 200, cash_fast).firm == "CheapCash"
    assert smart_average(OFFERS, 200, constraints=cash_fast) > 0


def test_smart_average_is_k_cheapest_mean():
    vals = sorted(o.cost_pct(200) for o in OFFERS)[:3]
    assert smart_average(OFFERS, 200) == pytest.approx(sum(vals) / 3)


def test_plan_batches_when_liquidity_cheap():
    total, sends = plan_schedule([200] * 12, OFFERS, lam=0.0,
                                 constraints=Constraints(pickup_methods=("Cash",)))
    monthly, _ = monthly_baseline([200] * 12, OFFERS,
                                  Constraints(pickup_methods=("Cash",)))
    assert total < monthly
    assert sum(s.amount for s in sends) == 2400
    assert all(len(s.covers_months) <= 3 for s in sends)


def test_plan_monthly_when_liquidity_expensive():
    total, sends = plan_schedule([200] * 12, OFFERS, lam=0.05)
    assert all(len(s.covers_months) == 1 for s in sends)


def test_plan_respects_cap_and_constraints():
    total, sends = plan_schedule(
        [200] * 12, OFFERS, lam=0.0, cap=400,
        constraints=Constraints(pickup_methods=("Cash",), max_speed_days=1))
    assert all(s.amount <= 400 for s in sends)
    assert all(s.offer.firm == "CheapCash" for s in sends)
    with pytest.raises(ValueError):
        plan_schedule([200] * 12, OFFERS, cap=100)
    with pytest.raises(ValueError):
        plan_schedule([200, -1], OFFERS)


def test_dp_is_exact_against_brute_force():
    rng = random.Random(7)
    for _ in range(30):
        offers = [offer(f"F{i}", rng.uniform(0, 8), rng.uniform(0, 12),
                        rng.uniform(-0.01, 0.05)) for i in range(4)]
        needs = [rng.choice([100, 200, 300]) for _ in range(6)]
        lam = rng.choice([0.0, 0.003, 0.01])
        total, _ = plan_schedule(needs, offers, lam=lam, max_batch=3)
        # brute force over compositions of 6 with parts <=3
        best = float("inf")
        def rec(i, acc):
            nonlocal best
            if i == len(needs):
                best = min(best, acc)
                return
            amount = 0
            for k in range(1, 4):
                if i + k > len(needs):
                    break
                amount += needs[i + k - 1]
                dev = min(sum(needs[i + j] * j for j in range(k)),
                          sum(needs[i + j] * (k - 1 - j) for j in range(k)))
                c = min(o.cost(amount) for o in offers)
                rec(i + k, acc + c + lam * dev)
        rec(0, 0.0)
        assert total == pytest.approx(best, abs=1e-6)


def test_fixed_batch_baseline_worse_than_adaptive():
    adaptive, _ = plan_schedule([200] * 12, OFFERS, lam=0.005)
    fixed, _ = fixed_batch_baseline([200] * 12, OFFERS, batch=3, lam=0.005)
    assert adaptive <= fixed + 1e-9


def test_split_send_gain_is_near_zero_guardrail():
    assert split_send_gain(OFFERS, 1000) == pytest.approx(0.0, abs=0.05)


def test_forecast_ewma_and_picks():
    assert ewma([2.0, 2.0, 2.0]) == pytest.approx(2.0)
    history = {"stable": [3.0, 3.0, 3.0], "spiky": [5.0, 5.0, 2.9]}
    assert pick_cheapest_last(history) == "spiky"
    assert pick_by_forecast(history) == "stable"


def test_rpw_row_conversion_and_filter():
    row = {"period": "2025_3Q", "source_code": "SAU", "source_name": "Saudi Arabia",
           "destination_code": "YEM", "destination_name": "Yemen, Rep.",
           "firm": "X", "firm_type": "MTO", "pickup method": "Cash",
           "payment instrument": "Cash", "speed actual": "Same day",
           "receiving network coverage": "High",
           "cc1 total cost %": 3.0, "cc2 total cost %": 2.0,
           "cc1 fx margin": 1.0, "cc2 fx margin": 1.0}
    o = offer_from_rpw_row(row)
    assert o.fee200 == pytest.approx(4.0) and o.fee500 == pytest.approx(5.0)
    row["cc1 total cost %"] = 99.0
    assert offer_from_rpw_row(row) is None


def test_dedupe_keeps_cheapest_per_product():
    a, b = offer("A", 4, 6, 0.01), offer("A", 8, 9, 0.02)
    assert dedupe([a, b]) == [a]  # b dominated on cost, same speed/coverage
    assert dedupe([a, b], mode="cheapest200") == [a]


def test_dedupe_pareto_keeps_faster_variant():
    slow_cheap = offer("A", 4, 6, 0.01, speed="3-5 days")
    fast = offer("A", 4.4, 6.4, 0.01, speed="Less than one hour")
    kept = dedupe([slow_cheap, fast])
    assert set(kept) == {slow_cheap, fast}
    # 0.1.0 rule discarded the fast variant entirely
    assert dedupe([slow_cheap, fast], mode="cheapest200") == [slow_cheap]
    # so a speed constraint could never be satisfied by firm A
    cons = Constraints(max_speed_days=1.0)
    assert cheapest(kept, 200, cons) is fast
    assert cheapest(dedupe([slow_cheap, fast], "cheapest200"), 200, cons) is None


def test_dedupe_pareto_keeps_amount_curve_variant_and_collapses_exact():
    cheap200 = offer("A", 2, 20, 0.01)    # cheap at 200, dear at 500
    cheap500 = offer("A", 6, 7, 0.01)     # dearer at 200, cheap at 500
    assert set(dedupe([cheap200, cheap500])) == {cheap200, cheap500}
    assert dedupe([cheap200, cheap200]) == [cheap200]
    with pytest.raises(ValueError):
        dedupe([cheap200], mode="bogus")


def test_analytics_and_sdg():
    rows = corridor_report(OFFERS)
    assert rows[0]["corridor"] == "SAU-YEM" and rows[0]["arab_corridor"]
    summary = sdg_summary(OFFERS)
    assert summary["all"]["corridors"] == 1
    assert summary["arab"]["corridors"] == 1


def test_store_worker_and_arabic_sheet(tmp_path):
    store = Store(str(tmp_path / "t.db"))
    store.add_snapshot("test", OFFERS)
    job_id = store.enqueue("plan", {"corridor": "SAU-YEM",
                                    "needs": [200] * 12,
                                    "constraints": {"pickup_methods": ["Cash"]}})
    assert process_all(store) == 1
    job = store.job(job_id)
    assert job["status"] == "done"
    result = json.loads(job["result"])
    assert result["saving_vs_monthly"] > 0
    sheet = arabic_sheet(result)
    assert "ورقة خطة التحويل" in sheet and "لا تمسك مالًا" in sheet
    bad = store.enqueue("plan", {"corridor": "XXX-YYY"})
    process_all(store)
    assert store.job(bad)["status"] == "error"


def test_example_snapshot_loads_and_plans():
    offers = dedupe(load_csv("examples/offers_2025q3.csv"))
    assert len(offers) > 5000
    yemen = [o for o in offers if o.corridor == "SAU-YEM"]
    assert yemen and all(o.is_arab_corridor for o in yemen)
    total, sends = plan_schedule([200] * 12, yemen, lam=0.005,
                                 constraints=Constraints(pickup_methods=("Cash",)))
    assert total > 0 and sends


def test_server_api_roundtrip(tmp_path):
    store = Store(str(tmp_path / "s.db"))
    store.add_snapshot("test", OFFERS)
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store, token="t"))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health") as r:
            assert json.loads(r.read())["status"] == "ok"
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/plan", method="POST",
            data=json.dumps({"corridor": "SAU-YEM", "needs": [200] * 12}).encode(),
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer t"})
        with urllib.request.urlopen(req) as r:
            body = json.loads(r.read())
        assert body["sarfwazn_pct"] > 0 and body["sends"]
        req = urllib.request.Request(f"http://127.0.0.1:{port}/api/jobs")
        with pytest.raises(urllib.error.HTTPError):
            urllib.request.urlopen(req)
    finally:
        server.shutdown()


# --- 0.3.0: amount-dependent FX margin (margin500) ---

def offer_m500(margin=0.03, margin500=0.01, fee200=4.0, fee500=6.0):
    return Offer(period="2025_3Q", source_code="SAU",
                 source_name="Saudi Arabia", dest_code="YEM",
                 dest_name="Yemen, Rep.", firm="M500", pickup_method="Cash",
                 speed="Same day", coverage="High", fee200=fee200,
                 fee500=fee500, margin=margin,
                 total_pct_200=(fee200 + margin * 200) / 2,
                 total_pct_500=(fee500 + (margin if margin500 is None
                                          else margin500) * 500) / 5,
                 margin500=margin500)


def test_margin500_exact_at_both_measured_points():
    o = offer_m500()  # margin 3% at 200, 1% at 500
    assert o.cost_pct(200) == pytest.approx(o.total_pct_200)
    assert o.cost_pct(500) == pytest.approx(o.total_pct_500)
    # legacy single-margin model would have said (6 + 0.03*500)/5
    assert o.cost_pct(500) != pytest.approx(4.2)


def test_margin_at_interpolates_and_clamps():
    o = offer_m500()
    assert o.margin_at(200) == pytest.approx(0.03)
    assert o.margin_at(350) == pytest.approx(0.02)   # midpoint
    assert o.margin_at(500) == pytest.approx(0.01)
    assert o.margin_at(50) == pytest.approx(0.03)    # clamped, no extrapolation
    assert o.margin_at(5000) == pytest.approx(0.01)  # clamped


def test_margin500_none_is_exactly_legacy():
    legacy = offer_m500(margin500=None)
    for amount in (10, 50, 200, 350, 500, 1000, 5000):
        assert legacy.margin_at(amount) == legacy.margin
        assert legacy.cost(amount) == pytest.approx(
            legacy.fee(amount) + legacy.margin * amount)
    assert legacy.to_dict()["margin500_pct"] is None
    assert offer_m500().to_dict()["margin500_pct"] == pytest.approx(1.0)


def test_rpw_row_keeps_cc2_margin():
    row = {"period": "2025_3Q", "source_code": "SAU",
           "source_name": "Saudi Arabia", "destination_code": "YEM",
           "destination_name": "Yemen, Rep.", "firm": "X",
           "firm_type": "MTO", "pickup method": "Cash",
           "payment instrument": "Cash", "speed actual": "Same day",
           "receiving network coverage": "High",
           "cc1 total cost %": 5.0, "cc2 total cost %": 2.2,
           "cc1 fx margin": 3.0, "cc2 fx margin": 1.0}
    o = offer_from_rpw_row(row)
    assert o.margin == pytest.approx(0.03)
    assert o.margin500 == pytest.approx(0.01)
    assert o.cost_pct(200) == pytest.approx(5.0)
    assert o.cost_pct(500) == pytest.approx(2.2)


def test_csv_roundtrip_new_and_old_format(tmp_path):
    new = tmp_path / "new.csv"
    save_csv([offer_m500(), offer_m500(margin500=None)], new)
    loaded = load_csv(new)
    assert loaded[0].margin500 == pytest.approx(0.01)
    assert loaded[0].cost_pct(500) == pytest.approx(2.2)
    assert loaded[1].margin500 is None  # empty cell -> fallback
    # old-format file (no margin500 column) still loads, legacy model
    old = tmp_path / "old.csv"
    old.write_text(
        "period,source_code,source_name,dest_code,dest_name,firm,"
        "firm_type,pickup_method,payment_instrument,speed,coverage,"
        "fee200,fee500,margin,total_pct_200,total_pct_500\n"
        "2025_3Q,SAU,Saudi Arabia,YEM,Yemen,X,,Cash,,Same day,High,"
        "4.0,6.0,0.03,5.0,2.2\n", encoding="utf-8")
    (o,) = load_csv(old)
    assert o.margin500 is None
    assert o.cost(500) == pytest.approx(6.0 + 0.03 * 500)  # 0.2.0 behaviour


def test_json_roundtrip_margin500_optional(tmp_path):
    base = {"period": "2025_3Q", "source_code": "SAU",
            "source_name": "Saudi Arabia", "dest_code": "YEM",
            "dest_name": "Yemen", "firm": "X", "fee200": 4.0,
            "fee500": 6.0, "margin": 0.03, "total_pct_200": 5.0,
            "total_pct_500": 2.2}
    p = tmp_path / "offers.json"
    p.write_text(json.dumps([base, {**base, "margin500": 0.01},
                             {**base, "margin500": None}]),
                 encoding="utf-8")
    a, b, c = load_json(p)
    assert a.margin500 is None and c.margin500 is None
    assert b.margin500 == pytest.approx(0.01)
    assert b.cost_pct(500) == pytest.approx(2.2)


# --- 0.4.0: strict request contract (no silent widening) ---

from sarfwazn.request import RequestContractError, parse_constraints


def _store_with_offers():
    store = Store(":memory:")
    store.add_snapshot("test", OFFERS)
    return store


def test_speed_zero_is_a_real_constraint_not_unconstrained():
    # Pre-0.4.0 `0 or inf` silently dropped max_speed_days=0.
    c = parse_constraints({"max_speed_days": 0})
    assert c.max_speed_days == 0
    store = _store_with_offers()
    with pytest.raises(ValueError, match="no feasible"):
        run_job(store, "plan", {"corridor": "SAU-YEM", "needs": [200] * 12,
                                "constraints": {"max_speed_days": 0}})


def test_typo_constraint_key_refused_by_name():
    store = _store_with_offers()
    with pytest.raises(RequestContractError, match="pickup_method"):
        run_job(store, "plan", {"corridor": "SAU-YEM", "needs": [200] * 12,
                                "constraints": {"pickup_method": ["Cash"]}})
    with pytest.raises(RequestContractError, match="pickup_methods"):
        run_job(store, "plan", {"corridor": "SAU-YEM", "needs": [200] * 12,
                                "constraints": {"pickup_methods": "Cash"}})


def test_negative_lambda_and_invalid_plan_fields_refused():
    store = _store_with_offers()
    for payload, field in [
            ({"lam": -0.05}, "lam"), ({"lam": float("nan")}, "lam"),
            ({"needs": []}, "needs"), ({"needs": [200, float("nan")]}, "needs"),
            ({"needs": [True] * 12}, "needs"), ({"max_batch": 0}, "max_batch"),
            ({"max_batch": 2.5}, "max_batch"), ({"cap": 0}, "cap"),
            ({"lamda": 0.5}, "lamda")]:
        with pytest.raises(RequestContractError, match=field):
            run_job(store, "plan",
                    {"corridor": "SAU-YEM", "needs": [200] * 12, **payload})


def test_valid_plan_unchanged_and_min_coverage_case_normalised():
    store = _store_with_offers()
    result = run_job(store, "plan", {"corridor": "SAU-YEM",
                                     "needs": [200] * 12,
                                     "constraints": {"min_coverage": "high"}})
    assert result["constraints"] == "coverage>=High"
    assert result["sarfwazn_total"] > 0
    with pytest.raises(RequestContractError, match="min_coverage"):
        parse_constraints({"min_coverage": "Medium"})


def test_http_malformed_json_and_contract_refusal_are_400(tmp_path):
    store = Store(str(tmp_path / "s.db"))
    store.add_snapshot("test", OFFERS)
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(store))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    try:
        for data, field in [(b"{not json", "body"),
                            (json.dumps({"corridor": "SAU-YEM",
                                         "lam": -1}).encode(), "lam")]:
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/api/plan", method="POST",
                data=data, headers={"Content-Type": "application/json"})
            with pytest.raises(urllib.error.HTTPError) as exc:
                urllib.request.urlopen(req)
            assert exc.value.code == 400
            assert json.loads(exc.value.read())["field"] == field
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/jobs/abc")
        assert exc.value.code == 400
    finally:
        server.shutdown()


def test_cli_invalid_exits_3_named_and_sdk_refuses_empty_needs(capsys):
    from sarfwazn.cli import main as cli_main
    from sarfwazn.client import SarfWaznClient
    with pytest.raises(SystemExit) as exc:
        cli_main(["plan", "--offers", "examples/offers_2025q3.csv",
                  "--corridor", "USA-PHL", "--lam", "-0.05"])
    assert exc.value.code == 3
    assert "lam" in capsys.readouterr().err
    with pytest.raises(RequestContractError, match="needs"):
        SarfWaznClient().plan("USA-PHL", needs=[])


# --- 0.5.0: atomic job claim + HTTP integrity ---
def test_stale_queued_job_does_not_steal_caller_result(tmp_path):
    # Regression: server enqueued then process_one() ran the OLDEST
    # queued job, so a stale job ahead made a valid POST return its
    # own still-queued job as 422 with no result.
    store = Store(str(tmp_path / "s.db"))
    store.add_snapshot("test", OFFERS)
    server = ThreadingHTTPServer(("127.0.0.1", 0),
                                 make_handler(store, token="t"))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    try:
        store.enqueue("plan", {"corridor": "XXX-YYY"})  # stale ahead
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/plan", method="POST",
            data=json.dumps({"corridor": "SAU-YEM",
                             "needs": [200] * 12}).encode(),
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer t"})
        with urllib.request.urlopen(req) as r:
            assert r.status == 200
            body = json.loads(r.read())
        assert body["sarfwazn_pct"] > 0 and body["sends"]
    finally:
        server.shutdown()


def test_concurrent_workers_execute_each_job_once(tmp_path):
    # Regression: no atomic claim + unserialised shared connection:
    # 10 threads / 30 jobs gave 88 finishes and sqlite errors.
    from sarfwazn.worker import process_one
    store = Store(str(tmp_path / "c.db"))
    store.add_snapshot("test", OFFERS)
    ids = [store.enqueue("plan", {"corridor": "SAU-YEM",
                                  "needs": [200] * 12})
           for _ in range(30)]
    errors = []

    def drain():
        try:
            while process_one(store):
                pass
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=drain) for _ in range(10)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert all(store.job(i)["status"] == "done" for i in ids)
    with store.lock:
        finishes = [r["detail"] for r in store.db.execute(
            "SELECT detail FROM audit WHERE action='job.finish'")]
    assert len(finishes) == len(set(finishes)) == 30
    # Claiming a finished job is a no-op, never a re-execution.
    assert process_one(store, ids[0]) is False


def test_metrics_auth_query_routing_and_body_cap(tmp_path):
    store = Store(str(tmp_path / "m.db"))
    store.add_snapshot("test", OFFERS)
    server = ThreadingHTTPServer(("127.0.0.1", 0),
                                 make_handler(store, token="t"))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    port = server.server_address[1]
    try:
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics")
        assert e.value.code == 401
        with urllib.request.urlopen(
                f"http://127.0.0.1:{port}/health?x=1") as r:
            assert r.status == 200
            assert r.headers["X-Content-Type-Options"] == "nosniff"
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/jobs?limit=5",
            headers={"Authorization": "Bearer t"})
        with urllib.request.urlopen(req) as r:
            assert r.status == 200
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/api/plan", method="POST",
            data=json.dumps({"corridor": "SAU-YEM", "needs": [200] * 12,
                             "pad": "x" * 6_000_000}).encode(),
            headers={"Content-Type": "application/json",
                     "Authorization": "Bearer t"})
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(req)
        assert e.value.code == 413
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/") as r:
            console = r.read().decode()
        assert "${x.name}" not in console and "esc(x.name)" in console
    finally:
        server.shutdown()


def test_ci_gate_pass_and_regression():
    from sarfwazn.gate import compare_snapshots
    from sarfwazn.ingest import dedupe, load_csv
    base = dedupe(load_csv("examples/ci-gate/baseline.csv"))
    passing = compare_snapshots(base, dedupe(load_csv("examples/ci-gate/candidate-pass.csv")))
    assert passing["passed"] and passing["common_corridors"] == 8
    regressed = compare_snapshots(base, dedupe(load_csv("examples/ci-gate/candidate-regressed.csv")))
    assert not regressed["passed"]
    assert regressed["worst_corridor"] == "SAU-YEM"
    assert regressed["worst_corridor_delta_pp"] == 3.0
    assert len(regressed["violations"]) == 3


def test_ci_gate_refusals_and_cli_exits():
    import subprocess, sys
    from sarfwazn.gate import compare_snapshots
    from sarfwazn.ingest import dedupe, load_csv
    base = dedupe(load_csv("examples/ci-gate/baseline.csv"))
    with pytest.raises(ValueError, match="no common corridors"):
        compare_snapshots(base, [o for o in base if o.corridor == "SAU-YEM"][:0] or
                          [type(o)(**{**o.__dict__, "source_code": "XXX"}) for o in base[:1]])
    with pytest.raises(Exception, match="max_mean_smart_increase_pp"):
        compare_snapshots(base, base, max_mean_smart_increase_pp=-1)
    for cand, code in (("candidate-pass.csv", 0), ("candidate-regressed.csv", 1)):
        r = subprocess.run([sys.executable, "-m", "sarfwazn", "gate", "--baseline",
                            "examples/ci-gate/baseline.csv", "--candidate",
                            f"examples/ci-gate/{cand}"],
                           capture_output=True, text=True,
                           env={"PYTHONPATH": "src", "PATH": "/usr/bin:/bin"})
        assert r.returncode == code


# --- 0.7.0: snapshot integrity (no silent pass on corrupt/mixed input) ---

def test_ingest_refuses_corrupt_rows_by_name(tmp_path):
    header = ("period,source_code,source_name,dest_code,dest_name,firm,"
              "fee200,fee500,margin,total_pct_200,total_pct_500\n")
    good = "2025_3Q,SAU,Saudi Arabia,YEM,Yemen,X,4.0,6.0,0.03,5.0,2.2\n"
    cases = [
        ("2025_3Q,SAU,Saudi Arabia,YEM,Yemen,X,nan,6.0,0.03,5.0,2.2\n", "fee200"),
        ("2025_3Q,SAU,Saudi Arabia,YEM,Yemen,X,inf,6.0,0.03,5.0,2.2\n", "fee200"),
        # corrupt-cheap: plausible-looking totals, impossible fee/margin
        ("2025_3Q,SAU,Saudi Arabia,YEM,Yemen,X,-1000,-1000,-0.5,5.0,2.2\n",
         r"modelled cost_pct\(200\)"),
        ("2025_3Q,SAU,Saudi Arabia,YEM,Yemen,X,4.0,6.0,1.5,5.0,2.2\n", "margin"),
        ("2025_3Q,SAU,Saudi Arabia,YEM,Yemen,,4.0,6.0,0.03,5.0,2.2\n", "firm"),
        ("2025_3Q,SAU,Saudi Arabia,YEM,Yemen,X,,6.0,0.03,5.0,2.2\n", "fee200"),
    ]
    for row, field in cases:
        p = tmp_path / "bad.csv"
        p.write_text(header + good + row, encoding="utf-8")
        with pytest.raises(ValueError, match=field):
            load_csv(p)
    p = tmp_path / "unknown.csv"
    p.write_text(header.replace("fee200", "fee_200") + good, encoding="utf-8")
    with pytest.raises(ValueError, match="unknown column"):
        load_csv(p)
    # JSON: typo'd key, missing field, string number all refused by name
    base = {"period": "2025_3Q", "source_code": "SAU",
            "source_name": "Saudi Arabia", "dest_code": "YEM",
            "dest_name": "Yemen", "firm": "X", "fee200": 4.0,
            "fee500": 6.0, "margin": 0.03, "total_pct_200": 5.0,
            "total_pct_500": 2.2}
    for bad in ({**base, "fee_200": 4.0},
                {k: v for k, v in base.items() if k != "fee200"},
                {**base, "fee200": "4.0"}, {**base, "fee200": True}):
        p = tmp_path / "bad.json"
        p.write_text(json.dumps([bad]), encoding="utf-8")
        with pytest.raises(ValueError, match="fee"):
            load_json(p)


def test_mixed_period_snapshot_refused_gate_and_analytics():
    from dataclasses import replace
    from sarfwazn.gate import compare_snapshots
    base = dedupe(load_csv("examples/ci-gate/baseline.csv"))
    regr = dedupe(load_csv("examples/ci-gate/candidate-regressed.csv"))
    # 0.6.0: appending old-period rows to the regressed candidate made
    # the gate PASS (mean 2.545 -> 2.272); now refused by name.
    mixed = regr + [replace(o, period="2025_2Q") for o in base]
    with pytest.raises(ValueError, match="candidate: snapshot: mixed periods"):
        compare_snapshots(base, mixed)
    with pytest.raises(ValueError, match="mixed periods"):
        corridor_report(mixed)
    # 0.8.0: an SDK-constructed NaN offer cannot even be constructed
    # (pre-0.8.0 replace() built it and only the gate refused it)
    with pytest.raises(ValueError, match="fee200"):
        [replace(o, fee200=float("nan")) if o.corridor == "SAU-YEM" else o
         for o in regr]
    # controls unchanged
    assert compare_snapshots(base, base)["passed"]
    assert not compare_snapshots(base, regr)["passed"]


def test_store_refuses_mixed_period_snapshot(tmp_path):
    from dataclasses import replace
    store = Store(str(tmp_path / "s.db"))
    with pytest.raises(ValueError, match="mixed periods"):
        store.add_snapshot("mixed", OFFERS + [replace(OFFERS[0],
                                                      period="2025_2Q")])
    sid = store.add_snapshot("ok", OFFERS)
    assert store.list_snapshots()[0]["id"] == sid
    assert store.list_snapshots()[0]["period"] == "2025_3Q"


# --- 0.8.0: domain integrity (construction cannot bypass validation) ---

def test_corrupt_offer_refused_at_construction_by_name():
    from dataclasses import replace
    good = OFFERS[0]
    cases = [
        ({"fee200": float("nan")}, "fee200"),
        ({"fee200": float("inf")}, "fee200"),
        ({"fee200": True}, "fee200"),          # 0.7.0: cheapest at 0.5%
        ({"fee200": "4.0"}, "fee200"),         # 0.7.0: unnamed TypeError
        ({"margin": 1.5}, "margin"),
        ({"margin500": float("nan")}, "margin500"),
        ({"total_pct_200": 999}, "total_pct_200"),
        ({"firm": ""}, "firm"),
        ({"period": ""}, "period"),
        # 0.7.0: cheapest at -50.0%, plan total -1200.0 choosing it
        ({"firm": "CorruptCo", "fee200": -1000, "fee500": -1000,
          "margin": -0.5, "total_pct_200": -50, "total_pct_500": -50},
         "total_pct_200"),
        # plausible totals, impossible modelled cost
        ({"fee200": -1000, "fee500": -1000, "margin": -0.5},
         r"modelled cost_pct\(200\)"),
    ]
    for changes, field in cases:
        with pytest.raises(ValueError, match=field):
            replace(good, **changes)
    # validate_offer still re-checks a forced-past-frozen offer,
    # with the caller's location prefix
    from sarfwazn.ingest import validate_offer
    forced = offer("Forced")
    object.__setattr__(forced, "fee200", float("nan"))
    with pytest.raises(ValueError, match=r"snapshot x: fee200"):
        validate_offer(forced, "snapshot x")
    # implausible RPW rows still filter to None, never raise
    row = {"period": "2025_3Q", "source_code": "SAU",
           "source_name": "Saudi Arabia", "destination_code": "YEM",
           "destination_name": "Yemen, Rep.", "firm": "X",
           "cc1 total cost %": 5.0, "cc2 total cost %": 2.2,
           "cc1 fx margin": 150.0, "cc2 fx margin": 1.0}
    assert offer_from_rpw_row(row) is None


def test_corrupt_constraints_refused_by_name():
    cases = [
        ({"pickup_methods": "Cash"}, "pickup_methods"),  # substring accident
        ({"firm_types": "Bank"}, "firm_types"),
        ({"exclude_firms": "X"}, "exclude_firms"),
        ({"pickup_methods": ("Cash", "")}, "pickup_methods"),
        ({"pickup_methods": (1,)}, "pickup_methods"),
        ({"max_speed_days": float("nan")}, "max_speed_days"),  # unconstrained
        ({"max_speed_days": -1}, "max_speed_days"),            # excludes all
        ({"max_speed_days": float("-inf")}, "max_speed_days"),
        ({"max_speed_days": "1"}, "max_speed_days"),           # unnamed crash
        ({"max_speed_days": True}, "max_speed_days"),
        ({"min_coverage": "Medium"}, "min_coverage"),
        ({"min_coverage": 1}, "min_coverage"),
    ]
    for kwargs, field in cases:
        with pytest.raises(ValueError, match=field):
            Constraints(**kwargs)
    # valid constraints unchanged; lists normalise, coverage case too
    c = Constraints(pickup_methods=["Cash"], max_speed_days=0,
                    min_coverage="high")
    assert c.pickup_methods == ("Cash",)
    assert c.max_speed_days == 0 and c.min_coverage == "High"
    assert Constraints().max_speed_days == float("inf")
    assert Constraints(max_speed_days=float("inf")).describe() == \
        "unconstrained"


def test_amount_refused_by_name_valid_unchanged():
    o = OFFERS[0]
    for bad in (float("nan"), float("inf"), float("-inf"), True, "200",
                0, -200, None):
        for fn in (o.fee, o.margin_at, o.cost, o.cost_pct, o.fee_pct):
            with pytest.raises(ValueError, match="amount"):
                fn(bad)
    assert o.cost(200) == pytest.approx(6.0)   # fee 4 + margin 1% x 200
    assert o.cost(200.0) == o.cost(200)


def test_domain_integrity_controls_unchanged():
    # examples/ci-gate/baseline.csv SAU-YEM controls, as measured on
    # unmodified 0.7.0: cheapest MoneyGram 2.3%, SmaRT 2.333,
    # corridor avg 2.401, plan_schedule([200]*12, lam=0.005) = 30.4
    from sarfwazn.curve import corridor_average
    base = load_csv("examples/ci-gate/baseline.csv")
    sau = [o for o in base if o.corridor == "SAU-YEM"]
    assert len(base) == 94 and len(sau) == 7
    assert cheapest(sau, 200).firm == "MoneyGram"
    assert cheapest(sau, 200).cost_pct(200) == pytest.approx(2.3)
    assert smart_average(sau, 200) == pytest.approx(2.333, abs=0.001)
    assert corridor_average(sau, 200) == pytest.approx(2.401, abs=0.001)
    total, _ = plan_schedule([200] * 12, sau, lam=0.005)
    assert total == pytest.approx(30.4)


# --- 0.9.0: resource envelope (tiny inputs cannot amplify) ---

def test_horizon_capped_by_name_boundary_accepted():
    from sarfwazn.analytics import savings_vs_average
    # 0.8.0: months unbounded (12000 accepted in 0.793s); a 20-byte
    # {"months": 10000000} job allocated a 10^7-entry needs list
    with pytest.raises(ValueError, match="months"):
        savings_vs_average(OFFERS, 200, 601)
    with pytest.raises(ValueError, match="needs"):
        plan_schedule([200] * 601, OFFERS)
    # boundary: 600 months (50 years) still plans
    total, _ = plan_schedule([200] * 600, OFFERS)
    assert total > 0
    assert savings_vs_average(OFFERS, 200, 600)["n_sends"] > 0
    # worker door: refused by field name, job recorded as error
    store = Store(":memory:")
    store.add_snapshot("t", OFFERS)
    from sarfwazn.worker import process_one
    jid = store.enqueue("savings", {"corridor": "SAU-YEM",
                                    "months": 10_000_000})
    assert process_one(store, jid)
    job = store.job(jid)
    assert job["status"] == "error"
    assert json.loads(job["result"])["field"] == "months"


def test_max_batch_capped_by_name_boundary_accepted():
    # 0.8.0: T=240 max_batch=240 took 0.976s vs 0.013s at 3 (75x)
    with pytest.raises(ValueError, match="max_batch"):
        plan_schedule([200] * 12, OFFERS, max_batch=37)
    with pytest.raises(ValueError, match="max_batch"):
        plan_schedule([200] * 12, OFFERS, max_batch=100_000)
    total, sends = plan_schedule([200] * 36, OFFERS, max_batch=36)
    assert total > 0 and sends


def test_split_grid_capped_by_name_boundary_accepted():
    # 0.8.0: units=amount/step unbounded and quadratic per offer;
    # amount=1e9 step=0.01 asked for a 10^11-entry DP list
    with pytest.raises(ValueError, match="step"):
        split_send_gain(OFFERS, 1e9, step=0.01)
    with pytest.raises(ValueError, match="step"):
        split_send_gain(OFFERS, 50050, step=50)   # 1001 units
    assert split_send_gain(OFFERS, 1000) == pytest.approx(0.0, abs=0.05)
    # boundary 1000 units accepted (small offer set keeps it fast)
    assert split_send_gain(OFFERS[:1], 50000, step=50) == \
        pytest.approx(0.0, abs=0.05)


def test_list_jobs_limit_capped_by_name():
    # 0.8.0: limit=-1 / 10**9 returned every job row
    store = Store(":memory:")
    for _ in range(5):
        store.enqueue("plan", {"corridor": "SAU-YEM"})
    for bad in (-1, 0, 1001, 10 ** 9):
        with pytest.raises(ValueError, match="limit"):
            store.list_jobs(bad)
    assert len(store.list_jobs(1000)) == 5   # boundary accepted
    assert len(store.list_jobs(2)) == 2
    assert len(store.list_jobs()) == 5       # default 20 unchanged


def test_resource_envelope_controls_unchanged():
    from sarfwazn.curve import corridor_average
    base = load_csv("examples/ci-gate/baseline.csv")
    sau = [o for o in base if o.corridor == "SAU-YEM"]
    assert len(base) == 94 and len(sau) == 7
    assert cheapest(sau, 200).firm == "MoneyGram"
    assert cheapest(sau, 200).cost_pct(200) == pytest.approx(2.3)
    assert smart_average(sau, 200) == pytest.approx(2.333, abs=0.001)
    assert corridor_average(sau, 200) == pytest.approx(2.401, abs=0.001)
    total, _ = plan_schedule([200] * 12, sau, lam=0.005)
    assert total == pytest.approx(30.4)
