"""A small clean utility for the tests: one well, six accounts, one year of monthly reads.

The default world fires no rule. Each builder takes overrides so a test changes one thing and
looks for one finding.
"""

import csv
import io
from collections import Counter
from datetime import date, timedelta

from water_loss.analysis import analyze
from water_loss.loader import load_text
from water_loss.model import (
    CUSTOMER_COLUMNS,
    DMA_COLUMNS,
    MASTER_COLUMNS,
    PRODUCTION_COLUMNS,
    READ_COLUMNS,
    UNBILLED_COLUMNS,
)
from water_loss.policy import default_policy

POLICY = default_policy()
START, END = date(2025, 7, 1), date(2026, 6, 30)
READ_DATES = [date(2025 + (5 + k) // 12, (5 + k) % 12 + 1, 15) for k in range(14)]


def _csv(cols, rows):
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(cols), lineterminator="\n")
    w.writeheader()
    for r in rows:
        w.writerow({k: r.get(k, "") for k in cols})
    return buf.getvalue()


def mtest(meter="MM-1", source="Well A", test_date="2026-03-01", accuracy="99.00"):
    return {"meter": meter, "source": source, "test_date": test_date, "accuracy_pct": accuracy}


TESTS = [mtest(test_date="2025-08-01", accuracy="100.00"), mtest()]


def prod(day, volume="10000", source="Well A", meter="MM-1"):
    return {"date": day if isinstance(day, str) else day.isoformat(), "source": source,
            "meter": meter, "volume_gal": volume}


PRODUCTION = [prod(START + timedelta(days=k)) for k in range((END - START).days + 1)]


def cust(account, cls="residential", size="5/8", year="2020", district="North zone",
         status="active"):
    return {"account": account, "class": cls, "meter_size": size, "meter_install_year": year,
            "district": district, "status": status}


CUSTOMERS = [cust("A-1"), cust("A-2", "commercial", "1", "2020"),
             cust("A-3", "irrigation", "1", "2018", "South zone"),
             cust("A-4", "residential", "none", "", "South zone"),
             cust("A-5", "wholesale", "6", "2022", "Transmission main"),
             cust("A-6", "residential", "5/8", "2010", "South zone", "inactive")]

STEP = {"A-1": 6000, "A-2": 30000, "A-5": 20000, "A-6": 0}
IRRIGATION = {7: 9000, 8: 9000, 9: 6000, 10: 2000, 5: 3000, 6: 7000}  # by read month


def read(account, day, value, estimated="N", meter_change=""):
    return {"account": account, "read_date": day if isinstance(day, str) else day.isoformat(),
            "read": str(value), "estimated": estimated, "meter_change": meter_change}


def series(account, start=100000):
    out, v = [], start
    for k, d in enumerate(READ_DATES):
        if k:
            v += IRRIGATION.get(d.month, 0) if account == "A-3" else STEP[account]
        out.append(read(account, d, v))
    return out


READS = [r for a in ("A-1", "A-2", "A-3", "A-5", "A-6") for r in series(a)]


def unb(day="2025-10-02", district="North zone", use="flushing", volume="25000",
        method="measured"):
    return {"date": day, "district": district, "use": use, "volume_gal": volume,
            "method": method}


UNBILLED = [unb(), unb("2026-02-11", "South zone", "fire", "8000", "estimated")]


def flow(district, at, gpm):
    return {"district": district, "timestamp": at, "inflow_gpm": gpm}


FLOWS = [flow("North zone", f"2025-07-0{d}T{h:02d}:00", "20.0" if h in (2, 3) else "60.0")
         for d in (1, 2) for h in range(24)]


def texts(production=None, tests=None, customers=None, reads=None, unbilled=None, flows=None):
    return (_csv(PRODUCTION_COLUMNS, PRODUCTION if production is None else production),
            _csv(MASTER_COLUMNS, TESTS if tests is None else tests),
            _csv(CUSTOMER_COLUMNS, CUSTOMERS if customers is None else customers),
            _csv(READ_COLUMNS, READS if reads is None else reads),
            _csv(UNBILLED_COLUMNS, UNBILLED if unbilled is None else unbilled),
            _csv(DMA_COLUMNS, FLOWS if flows is None else flows))


def load(**kw):
    return load_text(*texts(**kw))


def run(policy=POLICY, **kw):
    return analyze(load(**kw), policy)


def rules_of(policy=POLICY, **kw):
    an = run(policy, **kw)
    return sorted([i.rule for i in an.inputs.issues] + [f.rule for f in an.findings])


def counts_of(policy=POLICY, **kw):
    return Counter(rules_of(policy, **kw))


def with_reads(account, values, estimated=None, changes=None):
    """READS with one account's read values replaced, in date order."""
    est = estimated or {}
    chg = changes or {}
    mine = [read(account, d, v, "Y" if k in est else "N", "Y" if k in chg else "")
            for k, (d, v) in enumerate(zip(READ_DATES, values, strict=False))]
    return [r for r in READS if r["account"] != account] + mine


def steady(step, start=100000, n=14):
    return [start + step * k for k in range(n)]
