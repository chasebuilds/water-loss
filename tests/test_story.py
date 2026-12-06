"""The story finder on the small world: it finds what the data show and names nothing ahead."""

import inspect
from dataclasses import replace
from datetime import date, timedelta
from fractions import Fraction

from helpers import CUSTOMERS, POLICY, cust, flow, run

from water_loss import story
from water_loss.story import AGING_NEXT, LEAK_NEXT, billed_share

LOOSE = replace(POLICY, billed_flat_pct=Fraction(50))


def nights(values, district="North zone", start=date(2025, 7, 7)):
    out = []
    for k, v in enumerate(values):
        d = (start + timedelta(days=k)).isoformat()
        out += [flow(district, f"{d}T02:00", str(v)), flow(district, f"{d}T03:00", str(v))]
    return out


STEP = nights([10] * 56 + [40] * 56)
OLD_SOUTH = CUSTOMERS[:2] + [cust("A-3", "irrigation", "1", "2000", "South zone")] + CUSTOMERS[3:]


def test_clean_world_has_no_story():
    assert run().story is None


def test_leak_story_found():
    s = run(LOOSE, flows=STEP).story
    assert s["leak"]["district"] == "North zone" and s["leak"]["week"] == "2025-09-01"
    assert s["text"].startswith("Net minimum night flow in North zone stepped up from 9.9 gpm "
                                "to 39.9 gpm from the week of 2025-09-01 and stayed up")
    assert s["text"].endswith(LEAK_NEXT) and s["aging"] is None


def test_leak_needs_flat_billing():
    s = run(flows=STEP).story
    assert s is None


def test_leak_not_found_without_a_step():
    assert run(LOOSE, flows=nights([10] * 112)).story is None


def test_leak_in_unknown_district_is_not_a_story():
    assert run(LOOSE, flows=nights([10] * 56 + [40] * 56, "Zone Z")).story is None


def test_aging_story_found():
    s = run(customers=OLD_SOUTH).story
    a = s["aging"]
    assert a["district"] == "South zone" and s["leak"] is None
    assert a["under_pct"] >= 1.5 * a["system_under_pct"] and a["aged"] == 2
    assert s["text"].startswith("Apparent losses in South zone come mostly from an aging meter")
    assert s["text"].endswith(AGING_NEXT) and "shows no step" in s["text"]


def test_aging_ratio_policy():
    assert run(replace(POLICY, aging_ratio=Fraction(20)), customers=OLD_SOUTH).story is None


def test_both_stories_and_separately():
    s = run(LOOSE, customers=OLD_SOUTH, flows=STEP).story
    assert s["leak"]["district"] == "North zone" and s["aging"]["district"] == "South zone"
    assert "Separately, apparent losses in South zone" in s["text"]


def test_billed_share_before_and_after():
    an = run()
    b, a = billed_share(an.bill, POLICY, "Transmission main", date(2026, 1, 1))
    assert 0 < b < 100 and 0 < a < 100
    whole = billed_share(an.bill, POLICY, "Transmission main", date(2026, 1, 15))
    assert whole[0] == b  # a split mid-month leaves that month out of both sides


def test_story_module_names_no_district():
    src = inspect.getsource(story)
    for name in ("North zone", "East zone", "South zone", "West zone", "Central zone"):
        assert name not in src


def test_story_text_frames_next_steps_not_blame():
    s = run(LOOSE, customers=OLD_SOUTH, flows=STEP).story["text"].lower()
    assert "to investigate:" in s and "customer" in s
