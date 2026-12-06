# water-loss

[![ci](https://github.com/chasebuilds/water-loss/actions/workflows/ci.yml/badge.svg)](https://github.com/chasebuilds/water-loss/actions) ![python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue) ![license MIT](https://img.shields.io/badge/license-MIT-green)

Water loss audit for a small water utility, run on the files a utility already keeps: daily
production by source, master meter accuracy tests, the customer list, customer billing reads,
unbilled authorized use and district metered area inflow. It builds a water balance modeled on
the AWWA M36 / IWA water balance (system input volume, billed and unbilled authorized
consumption, apparent losses, real losses and non-revenue water), puts a dollar figure on
non-revenue water, works out the infrastructure leakage index from the UARL formula, trends
minimum night flow in every district metered area, and checks the billing reads, meters and
production records. Ten review rules `WL001` to `WL010` and five data-quality rules `DQ001` to
`DQ005` say where the records need a second look. Output is text, JSON, CSV and a single-file
HTML report with inline SVG charts, tabs, and light and dark themes.

**Who it's for:** water utility managers, operators, billing staff and the engineers or
consultants who help small systems with their annual water audit, who want to see where the
water went, which district is leaking, and which meters and billing records to check first.

**All data in this repository is synthetic.** The demo comes from a seeded generator in the
repo and describes Synthetic Water District (fictional): three wells and a surface plant, five
district metered areas (North, East, South, West and Central zone) and a wholesale
interconnect on the transmission main, 3,091 accounts with invented codes. There are no real
places, no customer names and no addresses anywhere in the files. Do not put a real utility's
billing records into the demo folders, an issue or a pull request.

**This is a review tool, not an official AWWA audit or validation.** The balance is modeled on
the AWWA M36 / IWA water balance and makes no compliance claim. A finding is a pattern in the
records worth a second look, not a conclusion about anyone: a read that went backwards can be a
keying slip, a zero-use account can be an empty house, and a night flow step can be a new
customer that runs at night. The story frames the planted leak as something to investigate: a
leak detection survey, recent main or service breaks, and valves between zones. Every
threshold and loss assumption in `policy.toml` is a local policy example, not a standard.

![Overview of the water-loss report, light theme](docs/overview-light.png)

![Districts tab with weekly minimum night flow and the night flow steps by district, dark theme](docs/districts-dark.png)

[Live example report](https://chasebuilds.github.io/water-loss/example-report.html) (the committed demo, rendered from synthetic data).

## What it answers

Numbers below are from the committed synthetic demo (`examples/demo`, audit period 2025-07-01
to 2026-06-30, 365 days). Volumes are whole gallons; MG is million gallons.

- How clean are the files? 1,458 production rows, 12 master meter tests, 3,091 accounts, 43,068 reads, 105 unbilled rows and 70,081 district flow readings; 10 rows have a data-quality error and leave the analysis, which keeps 1,457 production rows, 43,064 reads, 103 unbilled rows and 70,078 flow readings. Every planted record is found on the main seed and on seeds 1 to 4. The noise is not tuned to stay quiet: on the main seed 9 more meters in the aging district are past the 25-year limit (`WL005` 14, 5 of them planted), and on other seeds a random run of estimated reads also trips `WL002`.
- Where did the water go? Production as metered was 385,557,975 gallons. Corrected for master meter accuracy, system input volume is 388,114,350 gallons (388.114 MG), a master meter adjustment of 2,556,375 gallons. Billed metered consumption is 292,791,899 gallons (41,146,982 of it wholesale water exported) and billed unmetered consumption 876,000 gallons, so billed authorized consumption is 293,667,899 gallons. Unbilled metered use is 3,547,970 gallons and unbilled unmetered use 1,302,486 gallons, so unbilled authorized consumption is 4,850,456 gallons and authorized consumption 298,518,355 gallons. Water losses are 89,595,995 gallons: apparent losses of 6,498,361 gallons (unauthorized consumption 970,286, customer metering inaccuracies 4,796,095, systematic data handling errors 731,980) and real losses of 83,097,634 gallons.
- What does it cost? Non-revenue water is 94,446,451 gallons, 24.3% of system input volume (27.2% of water supplied, which leaves out the water exported), and $169,400.06: apparent losses $44,513.77 at the $6.85 retail rate per 1,000 gallons, real losses $117,998.64 and unbilled authorized use $6,887.65 at the $1.42 variable production cost per 1,000 gallons.
- How leaky is the system? ILI 3.96: current annual real losses of 227,665 gallons a day over unavoidable annual real losses of 57,461 gallons a day. Real losses are 73.7 gallons per connection per day and 3,648 gallons per mile of main per day.
- What changed, and where? Net minimum night flow in South zone stepped up from 26.8 gpm to 65.8 gpm from the week of 2026-01-12 and stayed up, while billed consumption there held flat (17.63% of system billed use before, 17.57% after). Separately, 526 of the 606 customer meters in West zone are 15 years or older, and its estimated under-registration is 4.63% of its billed metered consumption against 1.91% across the system. The code finds both from the files; no district is named in the story finder.
- Which meters need attention? Master meter MM-02 on Well 2 last tested at 96.80%, outside the 98% to 102% band, and MM-03 on Well 3 was last tested on 2025-03-26, more than 365 days before the period end.
- What should be reviewed? 36 review findings on 36 accounts, meters, sources and districts.

Planted in the demo: two rows each for `DQ001` to `DQ005`; `WL001` 3, `WL002` 2, `WL003` 3, `WL004` 3, `WL005` 5, `WL006` 2, `WL007` 3, `WL008` 2, `WL009` 2 and `WL010` 2. Noise is planted too, and none of it is a planted finding: monthly reads with route jitter and a few percent estimated, register rollover on 6 old high-use meters and 8 meter changes, irrigation meters idle all winter, summer use above winter, Well 3 off on low-demand days and a maintenance week on Well 2, master meter drift that is not a straight line, one district logging every 15 minutes, weekday swings and rain days in district inflow, and a repaired leak in East zone that raised night flow for 16 days and then came back down.

- Stdlib only at runtime (Python 3.11+). No dependencies.
- 1249 tests (the suite collects 1249 when this was written), ruff clean.
- Everything is deterministic: the generator is seeded with `random.Random(int)`, volumes are exact fractions rounded to whole gallons once per balance line, money is whole cents rounded half up once, and every check is plain code.
- Related: [utility-audit](https://github.com/chasebuilds/utility-audit), utility bill audit for
  the buildings that pay the bills, and [kycounties](https://github.com/chasebuilds/kycounties),
  county public data, built the same way.

## Quickstart

```text
pip install -e ".[dev]"
water-loss demo examples/demo
water-loss check examples/demo
water-loss check examples/demo --rule WL004
water-loss report examples/demo
water-loss report examples/demo --format html -o report.html
water-loss report examples/demo --format json
water-loss policy -o my-policy.toml
water-loss report my-utility --policy my-policy.toml
water-loss rules
```

`check` writes every finding as CSV and exits 1 when any data-quality error exists; review
findings alone exit 0. The report header names `utility` from the policy's `[audit]` table, and
the report opens with a synthetic-data notice only when the policy sets `synthetic = true` (the
demo policy does; leave it out or set it to false for a utility's own records). The path is a folder holding the six CSV files below; a `policy.toml`
in that folder is used when `--policy` is not given. The HTML report opens a tab from the query
string, such as `report.html?tab=districts&theme=dark`.

## Input

Volumes are whole gallons (`volume_gal`), customer reads are register readings in gallons,
flows are gallons per minute with up to three decimals, dates are `YYYY-MM-DD` and timestamps
`YYYY-MM-DDTHH:MM`. A minus sign on a volume or flow is `DQ003`.

`production.csv`: `date, source, meter, volume_gal`, one row per source per day.

`master_meters.csv` (reference data; any error stops the run with its line number):
`meter, source, test_date, accuracy_pct`, one row per accuracy test of a source meter.

`customers.csv` (reference data): `account, class, meter_size, meter_install_year, district,
status`. Class is residential, commercial, irrigation or wholesale; `meter_size` none means an
unmetered flat-rate account; status is active or inactive.

`reads.csv`: `account, read_date, read, estimated, meter_change`. `estimated` is Y or N;
`meter_change` is Y on the first read of a new meter, which starts from its own register.

`unbilled.csv`: `date, district, use, volume_gal, method`. Use is flushing, fire or municipal;
method is measured, estimated or blank.

`dma_flows.csv`: `district, timestamp, inflow_gpm`, the district meter's inflow at a regular
interval (hourly, or every 15 minutes).

## Definitions

| Term | Meaning |
| --- | --- |
| system input volume | production as metered, each day divided by its master meter's accuracy on that day (straight-line between tests, held flat before the first and after the last) |
| billed metered | the gallons between consecutive reads of each account, prorated by day into the audit period, wholesale (water exported) included. A rollover adds the register size; a meter change starts from zero; a read that went backwards stays as a negative cycle and is `WL001` |
| billed unmetered | `unmetered_gpd` (160) gallons a day for each active account with meter_size none |
| unbilled authorized | unbilled metered (method measured) plus unbilled unmetered (estimated or blank) |
| water losses | system input volume less authorized consumption |
| apparent losses | unauthorized consumption (`unauthorized_pct_of_siv` (0.25%) of system input volume) plus customer metering inaccuracies (billed x (100 - accuracy) / accuracy by meter age band, on retail meters: the wholesale export meter is a bulk meter whose error would correct the exported volume, so it is left out rather than costed at the retail rate) plus systematic data handling errors (`data_handling_pct_of_billed` (0.25%) of billed metered) |
| real losses | water losses less apparent losses |
| non-revenue water | system input volume less billed authorized consumption; its percent is shown of system input volume and of water supplied (system input volume less water exported) |
| cost | apparent losses at the retail rate, real losses and unbilled authorized at the variable production cost, both per 1,000 gallons, each rounded on the cent once |
| UARL | UARL (gallons/day) = (5.41 x Lm + 0.15 x Nc + 7.5 x Lp) x P, with Lm miles of main (62.4), Nc service connections (3,091), Lp = Nc x the private service line length (22 ft) / 5,280 and P average pressure (64 psi) |
| ILI | CARL over UARL, where CARL is real losses as gallons a day over the period. The report prints a caveat when Nc is under 3,000, density under 32 per mile, or pressure under 35 psi |
| minimum night flow | the lowest hourly average district inflow between 02:00 and 04:00; an hour counts with at least half its readings |
| net night flow | minimum night flow less legitimate night use, the policy's gallons an hour per active account by class (irrigation only in months 5 to 9), averaged by week (weeks start Monday, at least 4 nights) |
| step | the split between weeks with the largest rise in mean net night flow, a step when the rise is at least `mnf_step_gpm` (12) gpm, with at least `mnf_min_weeks` (6) weeks each side and `mnf_sustain_pct` (80%) of later weeks above the midpoint |
| story | the district whose net night flow stepped and stayed up while its share of billed use moved by less than `billed_flat_pct` (10%) of itself; and, separately, the district whose meter under-registration rate is at least `aging_ratio` (1.5) times the system rate |

Units: gallons, thousand gallons (kgal) and MG are never mixed in one sum; every sum is in
exact gallons and converted once for display. A row with a data-quality error leaves the
analysis: it is in no measure and no check. A review finding never removes a row.

## Rules

| Rule | Severity | What it flags |
| --- | --- | --- |
| DQ001 | error | Unreadable date or timestamp |
| DQ002 | error | Unknown account: a read names an account not in `customers.csv` |
| DQ003 | error | Negative volume or flow |
| DQ004 | error | Unreadable value: a blank or unreadable number, flag, use or method, or a production meter not in `master_meters.csv` |
| DQ005 | error | Duplicate row: a second production row for one source and date, or a second flow reading for one district and timestamp (the later row) |
| WL001 | review | Read went backwards without a meter change, and not a rollover |
| WL002 | review | `estimated_run` (3) or more estimated reads in a row |
| WL003 | review | `zero_cycles` (3) or more billing cycles in a row with zero use on an active account that is not irrigation |
| WL004 | review | A cycle's gallons a day at least `spike_multiple` (4) times the account's median and at least 300 gallons a day above it |
| WL005 | review | Customer meter older than `meter_max_age_years` (25) |
| WL006 | review | Master meter's latest test more than 365 days before the period end, or outside 98% to 102% |
| WL007 | review | Production gap day: a source with no row on a day between its first and last row in the period |
| WL008 | review | Unbilled use with no method (counted as unbilled unmetered) |
| WL009 | review | Account in a district not in the policy's list (kept in the system balance) |
| WL010 | review | Duplicate read: a second read for one account on one date (adds no volume) |

## Scope

This is an analytics sketch built from general knowledge of how small utilities balance
production against billing. It is not a billing system, not an official AWWA audit or
validation, not engineering advice and not a judgment about any person. It reads six files and
points at patterns; people with the context decide what they mean.

## Development

```text
python -m venv .venv
.venv/bin/pip install -e ".[dev]"     # on Windows: .venv\Scripts\pip
ruff check .
python -m pytest
```

The tests also run without installing: `pyproject.toml` puts `src` on the path, and the tests
that start `python -m water_loss` set `PYTHONPATH` for the child. The demo is regenerated byte
for byte by `water-loss demo examples/demo`; a test compares it with the committed files, and
`docs/example-report.html` is the same file as `examples/demo/out/report.html`.
