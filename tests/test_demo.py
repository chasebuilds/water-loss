"""The generator: every plant found on every seed, noise that may fire on its own, the story.

Each seed is analyzed once and boiled down to a small summary, so the full analysis of five
seeds is never held in memory at the same time.
"""

import csv
import io
import re
from collections import Counter
from datetime import date
from functools import lru_cache

import pytest
from helpers import POLICY

from water_loss import demo
from water_loss.analysis import analyze
from water_loss.loader import load_text
from water_loss.rules import RULES

SEEDS = [demo.SEED, 1, 2, 3, 4]


@lru_cache(maxsize=8)
def summary(seed):
    d = demo.generate(seed)
    an = analyze(load_text(*d.texts()), POLICY)
    cycles = [c for cs in an.bill.cycles.values() for c in cs]
    return {
        "facts": d.facts,
        "found": Counter(f.rule for f in an.inputs.issues) + Counter(f.rule for f in an.findings),
        "story": an.story, "balance": an.balance, "nights": an.nights,
        "districts": an.districts, "masters": an.masters, "monthly": an.monthly,
        "kinds": Counter(c.kind for c in cycles),
        "estimated_share": sum(r.estimated for r in an.inputs.reads) / len(an.inputs.reads),
        "gaps": sorted((f.text.split(" on ")[1][:10], f.subject) for f in an.findings
                       if f.rule == "WL007"),
        "findings": [(f.rule, f.subject) for f in an.findings],
        "customers": {a: (c.district, c.install_year) for a, c in an.inputs.customers.items()},
    }


def nights_of(seed):
    return {n["district"]: n for n in summary(seed)["nights"]}


def test_planted_covers_every_rule():
    assert set(demo.PLANTED) == set(RULES)


# Noise is left to fall where it falls: a run of estimated reads, or a meter past the age limit
# in the aging district, can fire on its own. Every other rule fires only where planted.
ORGANIC = {"WL002", "WL005"}
PLANT_KEYS = {"WL001": ("WL001",), "WL002": ("est3", "est4"), "WL003": ("WL003",),
              "WL004": ("WL004",), "WL005": ("WL005",), "WL009": ("WL009",),
              "WL010": ("WL010",)}


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("rule", list(RULES))
def test_rule_fires_its_planted_count(seed, rule):
    found = summary(seed)["found"][rule]
    if rule in ORGANIC:
        assert found >= demo.PLANTED[rule]
    else:
        assert found == demo.PLANTED[rule]


@pytest.mark.parametrize("seed", SEEDS)
@pytest.mark.parametrize("rule", sorted(PLANT_KEYS))
def test_every_planted_account_is_found(seed, rule):
    s = summary(seed)
    planted = {a for k in PLANT_KEYS[rule] for a in s["facts"]["plants"][k]}
    assert planted <= {subj for r, subj in s["findings"] if r == rule}


@pytest.mark.parametrize("seed", SEEDS)
def test_organic_findings_come_from_the_noise(seed):
    s = summary(seed)
    planted = {a for ks in PLANT_KEYS.values() for k in ks for a in s["facts"]["plants"][k]}
    for rule, subj in s["findings"]:
        if rule in ORGANIC and subj not in planted:
            if rule == "WL005":
                district, year = s["customers"][subj]
                assert district == s["facts"]["aging"]
                assert POLICY.end.year - year > POLICY.meter_max_age
    assert sum(r in ORGANIC and subj not in planted for r, subj in s["findings"]) < 20


def test_noise_fires_some_rules_on_its_own():
    """Data too clean is a red flag: across the seeds, the noise alone must trip both the
    estimated-read run rule and the meter age rule somewhere, as real records would."""
    extra = Counter()
    for seed in SEEDS:
        found = summary(seed)["found"]
        for rule in ORGANIC:
            extra[rule] += found[rule] - demo.PLANTED[rule]
    assert extra["WL002"] > 0 and extra["WL005"] > 0


@pytest.mark.parametrize("seed", SEEDS)
def test_story_finds_the_leak_district(seed):
    s = summary(seed)
    assert s["story"]["leak"]["district"] == s["facts"]["leak"]


@pytest.mark.parametrize("seed", SEEDS)
def test_story_finds_the_step_week(seed):
    s = summary(seed)
    week = date.fromisoformat(s["story"]["leak"]["week"])
    step = date.fromisoformat(s["facts"]["step_day"])
    assert 0 <= (step - week).days < 7 or 0 <= (week - step).days <= 7


@pytest.mark.parametrize("seed", SEEDS)
def test_leak_stays_up_and_billing_is_flat(seed):
    leak = summary(seed)["story"]["leak"]
    assert leak["rise"] >= 30 and leak["sustain_pct"] >= 90 and leak["weeks_after"] >= 12
    assert abs(leak["share_change_pct"]) < POLICY.billed_flat_pct


@pytest.mark.parametrize("seed", SEEDS)
def test_story_finds_the_aging_district(seed):
    s = summary(seed)
    a = s["story"]["aging"]
    assert a["district"] == s["facts"]["aging"] != s["facts"]["leak"]
    assert a["aged_pct"] >= 70 and not a["night_step"]
    assert a["under_pct"] >= 2 * a["system_under_pct"]


@pytest.mark.parametrize("seed", SEEDS)
def test_only_the_leak_district_steps(seed):
    s = summary(seed)
    steps = [n["district"] for n in s["nights"] if n["step"] and n["step"]["step"]]
    assert steps == [s["facts"]["leak"]]


@pytest.mark.parametrize("seed", SEEDS)
def test_repaired_leak_is_a_bump_not_a_step(seed):
    s = summary(seed)
    n = nights_of(seed)[s["facts"]["bump"]]
    nets = [w["net"] for w in n["weeks"]]
    base = sorted(nets)[len(nets) // 2]
    assert max(nets) - base >= 10 and not n["step"]["step"]


@pytest.mark.parametrize("seed", SEEDS)
def test_other_districts_aging_is_ordinary(seed):
    s = summary(seed)
    for d in s["districts"]:
        if d["district"] not in (s["facts"]["aging"], "Transmission main"):
            assert d["aged_pct"] < 20 and d["under_pct"] < 2


@pytest.mark.parametrize("seed", SEEDS)
def test_night_flow_is_not_a_straight_line(seed):
    for n in summary(seed)["nights"]:
        nets = [w["net"] for w in n["weeks"]]
        steps = {round(b - a, 1) for a, b in zip(nets, nets[1:], strict=False)}
        assert len(set(nets)) > 30 and len(steps) > 20


@pytest.mark.parametrize("seed", SEEDS)
def test_districts_do_not_look_alike(seed):
    nights = summary(seed)["nights"]
    befores = [n["weeks"][0]["net"] for n in nights]
    assert len(set(befores)) == len(befores)
    d = summary(seed)["districts"][:5]
    assert len({x["billed"] for x in d}) == 5 and len({x["accounts"] for x in d}) == 5


@pytest.mark.parametrize("seed", SEEDS)
def test_one_district_logs_every_fifteen_minutes(seed):
    assert {n["district"]: n["interval"] for n in summary(seed)["nights"]} == {
        **dict.fromkeys(demo.DMAS, 60), demo.QUARTER_HOUR: 15}


@pytest.mark.parametrize("seed", SEEDS)
def test_master_meter_roles(seed):
    s = summary(seed)
    roles = s["facts"]["roles"]
    for m in s["masters"]:
        if roles[m["meter"]] == "outside":
            assert m["outside"] and not m["overdue"] and m["last_accuracy"] < 98
        elif roles[m["meter"]] == "overdue":
            assert m["overdue"] and not m["outside"]
        else:
            assert m["status"] == "ok"


@pytest.mark.parametrize("seed", SEEDS)
def test_master_meter_drift_is_not_a_straight_line(seed):
    for m in summary(seed)["masters"]:
        accs = [t["accuracy"] for t in m["tests"]]
        assert len(accs) == 3 and round(accs[1] - accs[0], 2) != round(accs[2] - accs[1], 2)


@pytest.mark.parametrize("seed", SEEDS)
def test_master_meters_correct_production_up(seed):
    b = summary(seed)["balance"]
    assert b["master_adjustment"] > 0 and b["siv"] > b["siv_raw"]


@pytest.mark.parametrize("seed", SEEDS)
def test_gaps_are_the_planted_ones(seed):
    s = summary(seed)
    assert s["gaps"] == sorted(tuple(g) for g in s["facts"]["gaps"])


@pytest.mark.parametrize("seed", SEEDS)
def test_rollovers_and_meter_changes_are_handled(seed):
    k = summary(seed)["kinds"]
    assert k["rollover"] == demo.ROLLOVER_ACCOUNTS and k["meter_change"] == demo.METER_CHANGES
    assert k["backwards"] == demo.PLANTED["WL001"]


@pytest.mark.parametrize("seed", SEEDS)
def test_estimated_reads_are_a_few_percent(seed):
    assert 0.015 <= summary(seed)["estimated_share"] <= 0.045


@pytest.mark.parametrize("seed", SEEDS)
def test_balance_is_plausible(seed):
    b = summary(seed)["balance"]
    assert 15 <= b["nrw_pct"] <= 30 and 2 <= b["ili"] <= 6
    assert b["real"] > 8 * b["apparent"] > 0 and b["ili_caveats"] == []


@pytest.mark.parametrize("seed", SEEDS)
def test_summer_bills_more_than_winter(seed):
    m = {x["month"][5:]: x["billed_actual"] + x["billed_estimated"]
         for x in summary(seed)["monthly"]}
    assert m["07"] > m["01"] * 1.2 and m["08"] > m["02"] * 1.2


@pytest.mark.parametrize("seed", SEEDS)
def test_estimated_and_actual_both_billed_every_month(seed):
    for x in summary(seed)["monthly"]:
        assert x["billed_actual"] > 0 and x["billed_estimated"] > 0


def test_generation_is_deterministic():
    assert demo.generate(7).texts() == demo.generate(7).texts()


def test_seeds_differ():
    assert demo.generate(1).reads != demo.generate(2).reads


D = demo.generate()


def table(text):
    return list(csv.DictReader(io.StringIO(text)))


PROD, TESTS, CUST = table(D.production), table(D.master_meters), table(D.customers)
READS, UNB = table(D.reads), table(D.unbilled)


def test_sizes():
    assert len(CUST) == sum(demo.ACCOUNTS.values()) + 1 == 3091 == POLICY.connections
    assert len(READS) > 40_000 and len(PROD) > 1400 and len(TESTS) == 12 and len(UNB) > 90
    assert D.dma_flows.count("\n") > 70_000


def test_company_name_and_districts():
    assert demo.COMPANY == "Synthetic Water District (fictional)"
    assert set(demo.DMAS) | {demo.TRANSMISSION} == set(POLICY.districts)
    assert all(re.fullmatch(r"(North|East|South|West|Central) zone", d) for d in demo.DMAS)


def test_accounts_are_classes_with_unmetered_and_inactive():
    c = Counter(r["class"] for r in CUST)
    assert c["wholesale"] == 1 and c["irrigation"] == sum(demo.IRRIGATION.values())
    assert sum(r["meter_size"] == "none" for r in CUST) == 3 * len(demo.DMAS)
    assert sum(r["status"] == "inactive" for r in CUST) == 9 * len(demo.DMAS)


def test_reads_are_monthly_with_route_jitter():
    days = Counter(r["read_date"][8:] for r in READS if re.fullmatch(r"\d{4}-\d{2}-\d{2}",
                                                                     r["read_date"]))
    assert len(days) > 15
    per = Counter(r["account"] for r in READS)
    assert Counter(per.values()).most_common(1)[0][0] == 14


def test_read_dates_span_the_period():
    dates = sorted(r["read_date"] for r in READS if r["read_date"][:2] == "20")
    assert dates[0] < "2025-07-01" and dates[-1] > "2026-06-30"


def test_unbilled_has_every_use_and_both_methods():
    assert {r["use"] for r in UNB} == {"flushing", "fire", "municipal"}
    assert {r["method"] for r in UNB} == {"measured", "estimated", ""}


def test_well_three_is_off_on_low_demand_days():
    w3 = [int(r["volume_gal"]) for r in PROD if r["source"] == "Well 3"]
    assert 100 < sum(v == 0 for v in w3) < 260


def test_well_two_has_a_maintenance_week():
    assert sum(r["volume_gal"] == "0" for r in PROD if r["source"] == "Well 2") == 5


def test_production_rows_are_whole_gallons():
    assert all(r["volume_gal"].isdigit() for r in PROD)


def test_flows_have_a_night_low_and_a_morning_peak():
    rows = [line.split(",") for line in D.dma_flows.splitlines()[1:200]
            if line.startswith("North zone")]
    night = [float(r[2]) for r in rows if r[1][11:13] == "03"]
    morning = [float(r[2]) for r in rows if r[1][11:13] == "07"]
    assert min(morning) > 2 * max(night)


def test_write_demo_inputs_only(tmp_path):
    files = demo.write_demo(tmp_path, inputs_only=True)
    assert sorted(p.name for p in files) == sorted(
        ["production.csv", "master_meters.csv", "customers.csv", "reads.csv", "unbilled.csv",
         "dma_flows.csv", "policy.toml"])
    assert not (tmp_path / "out").exists()


def test_plant_error_when_too_few_candidates():
    with pytest.raises(demo.PlantError):
        demo.Gen(1).pick([], 1, "nothing")


def test_band_accuracy_matches_the_policy():
    for age in range(0, 40):
        assert demo.band_accuracy(age) == float(POLICY.band(age)[1])
