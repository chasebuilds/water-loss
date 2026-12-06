"""Records read from the input files, and a finding."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from fractions import Fraction

PRODUCTION_COLUMNS = ("date", "source", "meter", "volume_gal")
MASTER_COLUMNS = ("meter", "source", "test_date", "accuracy_pct")
CUSTOMER_COLUMNS = ("account", "class", "meter_size", "meter_install_year", "district",
                    "status")
READ_COLUMNS = ("account", "read_date", "read", "estimated", "meter_change")
UNBILLED_COLUMNS = ("date", "district", "use", "volume_gal", "method")
DMA_COLUMNS = ("district", "timestamp", "inflow_gpm")

CLASSES = ("residential", "commercial", "irrigation", "wholesale")
METER_SIZES = ("5/8", "3/4", "1", "1.5", "2", "3", "4", "6", "none")
STATUSES = ("active", "inactive")
USES = ("flushing", "fire", "municipal")
METHODS = ("measured", "estimated")
YES = ("y", "yes")
NO = ("", "n", "no")


@dataclass(frozen=True)
class Production:
    line: int
    day: date
    source: str
    meter: str
    volume: Fraction  # gallons as metered, before the master meter correction


@dataclass(frozen=True)
class MasterTest:
    line: int
    meter: str
    source: str
    day: date
    accuracy: Fraction  # percent: 98.5 means the meter registers 98.5% of the true volume


@dataclass(frozen=True)
class Customer:
    line: int
    account: str
    cls: str
    meter_size: str
    install_year: int | None
    district: str
    status: str

    @property
    def metered(self) -> bool:
        return self.meter_size != "none"

    @property
    def active(self) -> bool:
        return self.status == "active"


@dataclass(frozen=True)
class Read:
    line: int
    account: str
    day: date
    read: int  # register in whole gallons
    estimated: bool
    meter_change: bool  # first read of a new meter, which starts from zero


@dataclass(frozen=True)
class Unbilled:
    line: int
    day: date
    district: str
    use: str
    volume: Fraction  # gallons
    method: str  # measured, estimated or blank (WL008)


@dataclass(frozen=True)
class Flow:
    line: int
    district: str
    at: datetime  # start of the interval
    milli_gpm: int  # average inflow over the interval, thousandths of a gallon per minute


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    rule: str
    severity: str
    subject: str  # the account, meter, source or district the row is about
    field: str
    text: str
    gallons: int = 0  # volume at issue, when the rule has one

    def key(self) -> tuple[str, int, str]:
        return (self.file, self.line, self.rule)


@dataclass
class Inputs:
    production: list[Production]
    tests: list[MasterTest]
    customers: dict[str, Customer]
    reads: list[Read]
    unbilled: list[Unbilled]
    flows: list[Flow]
    issues: list[Finding] = field(default_factory=list)

    @property
    def meters(self) -> dict[str, str]:
        """Master meter to the source it measures."""
        return {t.meter: t.source for t in self.tests}
