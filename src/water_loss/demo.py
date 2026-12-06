"""Seeded generator for the synthetic demo: Synthetic Water District (fictional).

One year of production from three wells and a surface plant, master meter tests with drift
that is not a straight line, 3,091 customer accounts in five district metered areas plus a
wholesale interconnect on the transmission main, monthly reads with route jitter, estimated
reads, vacations, register rollover on old high-use meters and meter changes, unbilled
flushing, fire and municipal use, and hourly district inflow (15-minute in one district) with
seasonal irrigation, weekday swings and rain days.

Two patterns are planted for the story finder to find on its own: one district gets a new
leak (its night flow steps up and stays up while its customers use the same), and another
district has an old meter population. The district names for both are drawn from the seed.
Every review rule and data-quality rule is planted an exact number of times. The noise is left
to fall where it falls, so a run of estimated reads or a meter past the age limit in the aging
district can fire on its own as well, as it would in a utility's real records.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any

SEED = 20260630
START = date(2025, 7, 1)
END = date(2026, 6, 30)
SIM_START = date(2025, 5, 25)
SIM_END = date(2026, 7, 31)
COMPANY = "Synthetic Water District (fictional)"
DMAS = ("North zone", "East zone", "South zone", "West zone", "Central zone")
TRANSMISSION = "Transmission main"
QUARTER_HOUR = "Central zone"  # this district's flow meter logs every 15 minutes
ACCOUNTS = {"North zone": 640, "East zone": 590, "South zone": 655, "West zone": 610,
            "Central zone": 595}
COMMERCIAL = {"North zone": 30, "East zone": 44, "South zone": 26, "West zone": 22,
              "Central zone": 72}
IRRIGATION = {"North zone": 22, "East zone": 11, "South zone": 18, "West zone": 9,
              "Central zone": 15}
READ_DAY = {"North zone": 3, "East zone": 8, "South zone": 13, "West zone": 18,
            "Central zone": 22, TRANSMISSION: 24}
SOURCES = (("Well 1", "MM-01"), ("Well 2", "MM-02"), ("Well 3", "MM-03"),
           ("Surface plant", "MM-04"))
ROLLOVER = 10_000_000
BANDS = ((0, 99.5), (5, 99.0), (10, 98.0), (15, 96.0), (20, 94.5))
UNMETERED_PER_DISTRICT = 3
ROLLOVER_ACCOUNTS = 6
METER_CHANGES = 8
WHOLESALE_GPD = 115_000

PLANTED = {"DQ001": 2, "DQ002": 2, "DQ003": 2, "DQ004": 2, "DQ005": 2,
           "WL001": 3, "WL002": 2, "WL003": 3, "WL004": 3, "WL005": 5, "WL006": 2,
           "WL007": 3, "WL008": 2, "WL009": 2, "WL010": 2}

RESIDENTIAL_PROFILE = (0.0075, 0.0055, 0.0045, 0.0045, 0.006, 0.02, 0.055, 0.075, 0.068,
                       0.058, 0.05, 0.047, 0.046, 0.043, 0.041, 0.042, 0.047, 0.058, 0.068,
                       0.07, 0.064, 0.054, 0.04, 0.0235)
COMMERCIAL_PROFILE = (0.005, 0.004, 0.003, 0.003, 0.004, 0.01, 0.03, 0.06, 0.08, 0.085, 0.085,
                      0.085, 0.08, 0.08, 0.08, 0.075, 0.065, 0.05, 0.04, 0.03, 0.02, 0.015,
                      0.01, 0.008)
IRRIGATION_PROFILE = (0.01, 0.015, 0.03, 0.03, 0.2, 0.2, 0.08, 0.02, 0.005, 0.005, 0.005,
                      0.005, 0.005, 0.005, 0.005, 0.005, 0.005, 0.01, 0.02, 0.05, 0.1, 0.1,
                      0.08, 0.06)


class PlantError(RuntimeError):
    """The generator could not find enough rows to plant a rule on."""


def _norm(p: tuple[float, ...]) -> tuple[float, ...]:
    s = sum(p)
    return tuple(x / s for x in p)


PROFILES = {"residential": _norm(RESIDENTIAL_PROFILE), "commercial": _norm(COMMERCIAL_PROFILE),
            "irrigation": _norm(IRRIGATION_PROFILE)}


def _csv(header: list[str], rows: list[list[Any]]) -> str:
    return "\n".join([",".join(header)] + [",".join(str(c) for c in r) for r in rows]) + "\n"


def _days(a: date, b: date) -> list[date]:
    return [a + timedelta(days=k) for k in range((b - a).days + 1)]


def band_accuracy(age: int) -> float:
    acc = BANDS[0][1]
    for lo, a in BANDS:
        if age >= lo:
            acc = a
    return acc


@dataclass
class Demo:
    production: str
    master_meters: str
    customers: str
    reads: str
    unbilled: str
    dma_flows: str
    facts: dict[str, Any] = field(default_factory=dict)

    def texts(self) -> tuple[str, ...]:
        return (self.production, self.master_meters, self.customers, self.reads,
                self.unbilled, self.dma_flows)


@dataclass
class Account:
    id: str
    district: str
    cls: str
    base: float  # true gallons a day at a seasonal factor of 1
    size: str
    year: int | None
    status: str = "active"
    kind: str = "normal"
    accuracy: float = 100.0
    written_district: str = ""


class Gen:
    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)
        self.sim = _days(SIM_START, SIM_END)
        self.period = _days(START, END)
        self.leak, self.aging, self.bump = self.rng.sample(DMAS, 3)
        self.step_day = START + timedelta(days=7 * self.rng.randint(16, 34)
                                          + self.rng.randint(0, 6))
        self.bump_day = START + timedelta(days=7 * self.rng.randint(8, 28)
                                          + self.rng.randint(0, 6))
        self.bump_days = self.rng.randint(14, 24)
        self._calendar()

    def pick(self, items: list[Any], n: int, what: str) -> list[Any]:
        if len(items) < n:
            raise PlantError(f"only {len(items)} candidates to plant {what}, need {n}")
        return self.rng.sample(items, n)

    # -- weather and demand factors -------------------------------------------------------
    def _calendar(self) -> None:
        rng = self.rng
        rain, wet = [], False
        for d in self.sim:
            summer = d.month in (5, 6, 7, 8, 9)
            p = (0.42 if wet else 0.2) if summer else (0.5 if wet else 0.28)
            wet = rng.random() < p
            rain.append(wet)
        self.rain = rain
        f: dict[str, list[float]] = {c: [] for c in ("residential", "commercial", "irrigation",
                                                     "wholesale")}
        for i, d in enumerate(self.sim):
            doy = d.timetuple().tm_yday
            s = math.cos(2 * math.pi * (doy - 196) / 365.25)
            weekend = d.weekday() >= 5
            r = rain[i]
            f["residential"].append((1 + 0.21 * s) * (1.07 if weekend else 0.98)
                                    * (0.94 if r and d.month in (5, 6, 7, 8, 9) else 1.0))
            f["commercial"].append((1 + 0.07 * s) * (0.6 if weekend else 1.12))
            season_start, season_len = date(d.year, 4, 10), 193
            k = (d - season_start).days
            irr = math.sin(math.pi * k / season_len) ** 0.8 if 0 <= k <= season_len else 0.0
            after_rain = i > 0 and rain[i - 1]
            f["irrigation"].append(irr * (0.08 if r else 0.55 if after_rain else 1.0))
            f["wholesale"].append((1 + 0.12 * s) * (0.93 if weekend else 1.02)
                                  * rng.uniform(0.96, 1.04))
        self.factor = f
        self.prefix = {}
        for c, vs in f.items():
            acc, p = 0.0, [0.0]
            for v in vs:
                acc += v
                p.append(acc)
            self.prefix[c] = p

    def idx(self, d: date) -> int:
        return (d - SIM_START).days

    def use(self, a: Account, s: date, e: date) -> float:
        """True gallons from the day after s to e, inclusive."""
        p = self.prefix[a.cls]
        return a.base * (p[self.idx(e) + 1] - p[self.idx(s) + 1])

    # -- customers ------------------------------------------------------------------------
    def customers(self) -> list[Account]:
        rng = self.rng
        plan: list[tuple[str, str]] = []
        for dname, n in ACCOUNTS.items():
            plan += [(dname, "commercial")] * COMMERCIAL[dname]
            plan += [(dname, "irrigation")] * IRRIGATION[dname]
            plan += [(dname, "residential")] * (n - COMMERCIAL[dname] - IRRIGATION[dname])
        rng.shuffle(plan)
        out = []
        for k, (dname, cls) in enumerate(plan):
            if cls == "residential":
                base = min(900.0, max(25.0, 70 + rng.gammavariate(2.2, 55)))
                size = "5/8" if rng.random() < 0.86 else "3/4"
            elif cls == "commercial":
                base = min(9000.0, max(150.0, math.exp(rng.gauss(6.5, 0.7))))
                size = "1" if base < 600 else "1.5" if base < 1500 else "2" if base < 4000 \
                    else "3"
            else:
                base = min(4000.0, max(400.0, math.exp(rng.gauss(7.2, 0.45))))
                size = "1" if base < 1500 else "1.5"
            if dname == self.aging and rng.random() < 0.86:
                year = 2011 - int(rng.triangular(0, 12, 5))
            else:
                year = 2025 - int(rng.triangular(0, 19, 3))
            out.append(Account(f"A-{10001 + k}", dname, cls, base, size, year))
        for dname in DMAS:
            res = [a for a in out if a.district == dname and a.cls == "residential"]
            for a in rng.sample(res, UNMETERED_PER_DISTRICT):
                a.size, a.year, a.kind = "none", None, "unmetered"
            for a in rng.sample([a for a in res if a.kind == "normal"], 9):
                a.status, a.kind, a.base = "inactive", "vacant", 0.0
        out.append(Account(f"A-{10001 + len(plan)}", TRANSMISSION, "wholesale",
                           float(WHOLESALE_GPD), "6", 2022, kind="wholesale"))
        return out

    def assign_kinds(self, accts: list[Account]) -> dict[str, list[Account]]:
        rng = self.rng
        normal = [a for a in accts if a.kind == "normal"]
        roll = [a for a in normal if a.cls == "commercial" and 1000 <= a.base <= 9000
                and a.year is not None and 2026 - a.year >= 12]
        for a in self.pick(roll, ROLLOVER_ACCOUNTS, "rollover noise"):
            a.kind = "rollover"
        for a in self.pick([a for a in normal if a.kind == "normal" and a.cls != "irrigation"],
                           METER_CHANGES, "meter changes"):
            a.kind = "meter_change"
        res = [a for a in normal if a.kind == "normal" and a.cls == "residential"]
        for a in rng.sample(res, 130):
            a.kind = "vacation"
        clean = [a for a in normal if a.kind == "normal" and a.cls in ("residential",
                                                                        "commercial")
                 and a.base >= 150]
        plants: dict[str, list[Account]] = {}
        need = (("WL001", 3), ("est3", 1), ("est4", 1), ("WL003", 3), ("WL004", 3),
                ("WL005", 5), ("WL009", 2), ("WL010", 2), ("DQ001", 1), ("DQ004", 1))
        chosen = self.pick(clean, sum(n for _, n in need), "clean accounts")
        for what, n in need:
            plants[what], chosen = chosen[:n], chosen[n:]
            for a in plants[what]:
                a.kind = what
        for a in plants["WL005"]:
            a.year = rng.randint(1994, 1999)
        for a in plants["WL009"]:
            name = a.district
            cut = rng.randint(1, 3)
            a.written_district = name[:cut] + name[cut + 1:]
        for a in accts:
            if a.year is not None:
                acc = band_accuracy(2026 - a.year) + rng.gauss(0, 0.6)
                a.accuracy = min(acc, 100.4)
        return plants

    # -- reads ----------------------------------------------------------------------------
    def read_dates(self, district: str, offset: int) -> list[date]:
        out = []
        for k in range(14):
            y, m = 2025 + (5 + k) // 12, (5 + k) % 12 + 1
            day = READ_DAY[district] + offset + self.rng.choice((-1, 0, 0, 0, 1, 2))
            d = date(y, m, max(1, min(day, 28)))
            if d.weekday() == 6:
                d += timedelta(days=1)
            out.append(d)
        return out

    def reads(self, accts: list[Account]) -> list[list[Any]]:
        rng = self.rng
        rows: list[list[Any]] = []
        for a in accts:
            if a.kind == "unmetered":
                continue
            dates = self.read_dates(a.district, rng.randint(0, 2))
            if a.kind == "wholesale":
                reg = 120_000_000 + rng.randint(0, 9_000_000)
            elif a.kind == "rollover":
                reg = ROLLOVER - int(a.base * 30 * rng.uniform(2.5, 9.5))
            else:
                age = 0 if a.year is None else 2026 - a.year
                reg = int(a.base * 365 * max(age, 0.4) * rng.uniform(0.5, 1.0)) % 4_500_000
            n = len(dates)
            est = [False] * n
            if a.kind in ("normal", "wholesale"):
                for j in range(1, n):
                    if rng.random() < 0.03:
                        est[j] = True
            if a.kind in ("est3", "est4"):
                run = 3 if a.kind == "est3" else 4
                j0 = rng.randint(2, n - run - 1)
                for j in range(j0, j0 + run):
                    est[j] = True
            vac = set()
            if a.kind == "vacation":
                j0 = rng.randint(1, n - 2)
                vac = {j0} if rng.random() < 0.6 else {j0, j0 + 1}
            stuck = rng.randint(4, 9) if a.kind == "WL003" else n
            spike = rng.randint(3, 11) if a.kind == "WL004" else -1
            back = rng.randint(3, 11) if a.kind == "WL001" else -1
            change = rng.randint(3, 11) if a.kind == "meter_change" else -1
            written = reg
            for j, d in enumerate(dates):
                flag_change = ""
                if j:
                    true = self.use(a, dates[j - 1], d) * math.exp(rng.gauss(0, 0.07))
                    if j in vac:
                        true = 0.0
                    if j == spike:
                        true *= rng.uniform(7.0, 10.0)
                    inc = round(true * a.accuracy / 100)
                    if j > stuck:
                        inc = 0
                    if j == change:
                        a.year = d.year
                        a.accuracy = min(band_accuracy(0) + rng.gauss(0, 0.3), 100.4)
                        reg = round(inc * rng.uniform(0.2, 0.8))
                        flag_change = "Y"
                    else:
                        reg += inc
                value = reg % ROLLOVER if a.kind != "wholesale" else reg
                if est[j] and j:
                    value = written + round(0.85 * max(reg - written, 0)) if not flag_change \
                        else value
                if j == back:
                    value = max(0, written - rng.randint(1500, 40000))
                rows.append([a.id, d.isoformat(), value, "Y" if est[j] else "N", flag_change])
                written = value if j != back else reg
                if est[j]:
                    written = value
        rows.sort(key=lambda r: (r[1], r[0]))
        return rows

    # -- unbilled use ---------------------------------------------------------------------
    def unbilled(self) -> tuple[list[list[Any]], dict[tuple[str, date], list[tuple[int, int,
                                                                                    float]]]]:
        rng = self.rng
        rows: list[list[Any]] = []
        extra: dict[tuple[str, date], list[tuple[int, int, float]]] = {}

        def add(d: date, dist: str, use: str, vol: int, method: str, hour: int,
                hours: int) -> None:
            rows.append([d.isoformat(), dist, use, vol, method])
            extra.setdefault((dist, d), []).append((hour, hours, vol / (hours * 60)))

        for a, b, n in ((date(2025, 9, 15), date(2025, 10, 24), 17),
                        (date(2026, 4, 6), date(2026, 5, 15), 19)):
            span = (b - a).days
            for _ in range(n):
                d = a + timedelta(days=rng.randint(0, span))
                if d.weekday() >= 5:
                    d -= timedelta(days=2)
                method = "measured" if rng.random() < 0.62 else "estimated"
                add(d, rng.choice(DMAS), "flushing", rng.randint(15, 110) * 1000
                    + rng.randint(0, 999), method, rng.randint(8, 12), rng.randint(2, 4))
        for _ in range(9):
            d = START + timedelta(days=rng.randint(3, 360))
            add(d, rng.choice(DMAS), "fire", rng.randint(4, 45) * 1000, "estimated",
                rng.randint(9, 20), rng.randint(1, 3))
        for dist in DMAS:
            for m in range(12):
                y, mo = 2025 + (6 + m) // 12, (6 + m) % 12 + 1
                first = date(y, mo, 1)
                last = date(y + (mo == 12), mo % 12 + 1, 1) - timedelta(days=1)
                summer = mo in (5, 6, 7, 8, 9)
                vol = int(rng.uniform(45, 80) if summer else rng.uniform(18, 34)) * 1000 \
                    + rng.randint(0, 999)
                rows.append([last.isoformat(), dist, "municipal", vol, "measured"])
                n_days = (last - first).days + 1
                for d in _days(first, last):
                    extra.setdefault((dist, d), []).append((7, 12, vol / (n_days * 12 * 60)))
        rows.sort(key=lambda r: (r[0], r[1], r[2]))
        return rows, extra

    # -- district flows -------------------------------------------------------------------
    def flows(self, accts: list[Account], extra: dict[tuple[str, date], list[tuple[int, int,
                                                                                  float]]]
              ) -> tuple[list[list[Any]], dict[date, float]]:
        rng = self.rng
        base: dict[str, dict[str, float]] = {d: {"residential": 0.0, "commercial": 0.0,
                                                 "irrigation": 0.0} for d in DMAS}
        for a in accts:
            if a.district in base and a.status == "active":
                base[a.district][a.cls] += a.base
        rows: list[list[Any]] = []
        daily: dict[date, float] = {d: 0.0 for d in self.period}
        for dist in DMAS:
            leak0 = rng.uniform(14, 30)
            drift = rng.uniform(-1.5, 3.0)
            step = rng.uniform(32, 45) if dist == self.leak else 0.0
            bump = rng.uniform(18, 26) if dist == self.bump else 0.0
            wob = 0.0
            quarter = dist == QUARTER_HOUR
            for i, d in enumerate(self.period):
                wob = 0.92 * wob + rng.gauss(0, 0.6)
                k = self.idx(d)
                leak = leak0 + drift * i / 365 + wob
                if step and d >= self.step_day:
                    leak += step * min(1.0, ((d - self.step_day).days + 1) / 3)
                if bump and self.bump_day <= d < self.bump_day + timedelta(days=self.bump_days):
                    leak += bump
                ev = extra.get((dist, d), [])
                for h in range(24):
                    dem = sum(base[dist][c] * self.factor[c][k] * PROFILES[c][h]
                              for c in PROFILES) / 60
                    gpm = dem + leak * (1.08 if h < 6 else 1.0)
                    for h0, n, g in ev:
                        if h0 <= h < h0 + n:
                            gpm += g
                    if quarter:
                        for q in range(4):
                            v = max(0.0, gpm + rng.gauss(0, 0.012 * dem + 1.8))
                            rows.append([dist, f"{d.isoformat()}T{h:02d}:{15 * q:02d}",
                                         f"{v:.1f}"])
                            daily[d] += v * 15
                    else:
                        v = max(0.0, gpm + rng.gauss(0, 0.012 * dem + 0.6))
                        rows.append([dist, f"{d.isoformat()}T{h:02d}:00", f"{v:.1f}"])
                        daily[d] += v * 60
        return rows, daily

    # -- production and master meters -----------------------------------------------------
    def master_curves(self) -> dict[str, dict[str, Any]]:
        rng = self.rng
        roles = ["overdue", "outside", "normal", "normal"]
        rng.shuffle(roles)
        out = {}
        for (source, meter), role in zip(SOURCES, roles, strict=True):
            while True:
                p = {"role": role, "a0": rng.uniform(99.7, 100.6),
                     "drift": rng.uniform(0.15, 0.5), "amp": rng.uniform(0.08, 0.2),
                     "phase": rng.uniform(0, 2 * math.pi), "source": source}
                if role == "overdue":
                    days = [date(2023, 10, 1), date(2024, 8, 1), date(2025, 3, 1)]
                elif role == "outside":
                    days = [date(2024, 6, 1), date(2025, 5, 1), date(2026, 2, 1)]
                else:
                    days = [date(2024, 7, 1), date(2025, 4, 1), date(2025, 11, 1)]
                p["tests"] = [(d + timedelta(days=rng.randint(0, 40)),
                               round(self.meter_acc(p, d) + rng.gauss(0, 0.07), 2))
                              for d in days]
                last = p["tests"][-1][1]
                if (last < 97.8) if role == "outside" else (98.2 <= last <= 101.8):
                    break
            out[meter] = p
        return out

    @staticmethod
    def meter_acc(p: dict[str, Any], d: date) -> float:
        t = max(0.0, (d - date(2024, 6, 1)).days / 365.25)
        a = p["a0"] - p["drift"] * t ** 1.3 + p["amp"] * math.sin(2 * math.pi * t + p["phase"])
        if p["role"] == "outside":
            a -= 3.0 * min(1.0, max(0.0, (d - date(2025, 9, 1)).days / 150))
        return a

    def production(self, daily: dict[date, float], accts: list[Account],
                   curves: dict[str, dict[str, Any]]) -> list[list[Any]]:
        rng = self.rng
        wholesale = next(a for a in accts if a.cls == "wholesale")
        totals = []
        tank = 0.0
        for d in self.period:
            k = self.idx(d)
            tank = 0.5 * tank + rng.gauss(0, 0.02)
            t = (daily[d] + wholesale.base * self.factor["wholesale"][k] + 9 * 1440) * (1 + tank)
            totals.append(t)
        median = sorted(totals)[len(totals) // 2]
        well2_down = START + timedelta(days=rng.randint(200, 240))
        rows = []
        for d, t in zip(self.period, totals, strict=True):
            on3 = t > median * rng.uniform(0.97, 1.03)
            down2 = well2_down <= d < well2_down + timedelta(days=5)
            share = {"Well 1": 0.3, "Well 2": 0.25, "Well 3": 0.15 if on3 else 0.0,
                     "Surface plant": 0.3}
            if down2:
                share["Well 2"] = 0.0
            share = {s: v * rng.uniform(0.95, 1.05) for s, v in share.items()}
            tot = sum(share.values())
            for source, meter in SOURCES:
                true = t * share[source] / tot
                metered = round(true * self.meter_acc(curves[meter], d) / 100)
                rows.append([d.isoformat(), source, meter, metered])
        return rows

    # -- everything -----------------------------------------------------------------------
    def run(self) -> Demo:
        rng = self.rng
        accts = self.customers()
        plants = self.assign_kinds(accts)
        reads = self.reads(accts)
        unbilled, extra = self.unbilled()
        flows, daily = self.flows(accts, extra)
        curves = self.master_curves()
        prod = self.production(daily, accts, curves)

        # data-quality plants
        by_acct: dict[str, list[int]] = {}
        for i, r in enumerate(reads):
            by_acct.setdefault(r[0], []).append(i)

        def mid_row(a: Account) -> int:
            return rng.choice(by_acct[a.id][3:11])

        i = mid_row(plants["DQ001"][0])
        y, m = reads[i][1][:4], int(reads[i][1][5:7])
        reads[i][1] = f"{y}-02-30" if m == 2 else f"{y}-{m:02d}-32"
        i = mid_row(plants["DQ004"][0])
        reads[i][2] = str(reads[i][2])[:-3] + "O" + str(reads[i][2])[-2:] \
            if len(str(reads[i][2])) > 3 else "4O5"
        dups = []
        for a in plants["WL010"]:
            dups.append(mid_row(a))
        for i in sorted(dups, reverse=True):
            reads.insert(i + 1, list(reads[i]))
        for n in range(2):
            at = rng.randint(100, len(reads) - 100)
            reads.insert(at, [f"A-9{9001 + n}", reads[at][1], rng.randint(10_000, 900_000),
                              "N", ""])

        u_ok = [k for k, r in enumerate(unbilled) if r[2] != "municipal"]
        bad = self.pick(u_ok, 4, "unbilled rows")
        unbilled[bad[0]][4] = ""
        unbilled[bad[1]][4] = ""
        d0 = date.fromisoformat(unbilled[bad[2]][0])
        unbilled[bad[2]][0] = f"{d0.month:02d}/{d0.day:02d}/{d0.year}"
        unbilled[bad[3]][3] = f"-{unbilled[bad[3]][3]}"

        day_rows = [k for k, r in enumerate(flows) if r[0] != QUARTER_HOUR
                    and r[1][11:13] in ("11", "12", "13")]
        neg, unread = self.pick(day_rows, 2, "flow rows")
        flows[neg][2] = "-" + flows[neg][2]
        flows[unread][2] = "n/a"
        night_rows = [k for k, r in enumerate(flows) if r[0] != QUARTER_HOUR
                      and r[1][11:13] == "02"]
        dup = self.pick(night_rows, 1, "flow duplicate")[0]
        flows.insert(dup + 1, [flows[dup][0], flows[dup][1],
                               f"{float(flows[dup][2]) + rng.uniform(5, 30):.1f}"])

        # production: gaps and a duplicate day
        inner = [k for k, r in enumerate(prod) if r[0] not in (START.isoformat(),
                                                               END.isoformat())]
        picks = self.pick(inner, 4, "production rows")
        gaps, dup_p = picks[:3], picks[3]
        if len({(prod[k][0], prod[k][1]) for k in picks}) < 4:
            raise PlantError("production plants collide")
        gap_rows = {(prod[k][0], prod[k][1]) for k in gaps}
        copy = [prod[dup_p][0], prod[dup_p][1], prod[dup_p][2],
                round(int(prod[dup_p][3]) * rng.uniform(1.02, 1.2))]
        prod.insert(dup_p + 1, copy)
        prod = [r for r in prod if (r[0], r[1]) not in gap_rows]

        tests = []
        for meter, p in sorted(curves.items()):
            for d, acc in p["tests"]:
                tests.append([meter, p["source"], d.isoformat(), f"{acc:.2f}"])
        cust = [[a.id, a.cls, a.size, "" if a.year is None else a.year,
                 a.written_district or a.district, a.status] for a in accts]
        return Demo(
            production=_csv(["date", "source", "meter", "volume_gal"], prod),
            master_meters=_csv(["meter", "source", "test_date", "accuracy_pct"], tests),
            customers=_csv(["account", "class", "meter_size", "meter_install_year", "district",
                            "status"], cust),
            reads=_csv(["account", "read_date", "read", "estimated", "meter_change"], reads),
            unbilled=_csv(["date", "district", "use", "volume_gal", "method"], unbilled),
            dma_flows=_csv(["district", "timestamp", "inflow_gpm"], flows),
            facts={"leak": self.leak, "aging": self.aging, "bump": self.bump,
                   "step_day": self.step_day.isoformat(),
                   "bump_day": self.bump_day.isoformat(), "bump_days": self.bump_days,
                   "roles": {m: p["role"] for m, p in curves.items()},
                   "plants": {k: [a.id for a in v] for k, v in plants.items()},
                   "gaps": sorted(gap_rows)})


def generate(seed: int = SEED) -> Demo:
    return Gen(seed).run()


def write_demo(folder: str | Path, inputs_only: bool = False, seed: int = SEED) -> list[Path]:
    from water_loss.analysis import analyze
    from water_loss.html_report import to_html
    from water_loss.loader import FILES, load_text
    from water_loss.policy import POLICY_TOML, default_policy
    from water_loss.reports import findings_csv, to_json, to_text

    d = generate(seed)
    root = Path(folder)
    root.mkdir(parents=True, exist_ok=True)
    files = dict(zip(FILES, d.texts(), strict=True))
    files["policy.toml"] = POLICY_TOML
    if not inputs_only:
        an = analyze(load_text(*d.texts()), default_policy())
        files.update({"out/findings.csv": findings_csv(an), "out/report.txt": to_text(an),
                      "out/report.json": to_json(an), "out/report.html": to_html(an)})
    out = []
    for name, text in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
        out.append(p)
    return out
