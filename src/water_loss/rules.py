"""Rule ids: data-quality errors DQ001 and up, review findings WL001 and up.

A data-quality error means a row cannot be read or trusted, so it leaves the analysis. A review
finding is a pattern worth a second look on rows that were read fine; those rows stay in every
measure. A finding describes records and equipment, never a person.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Rule:
    id: str
    severity: str  # "error" (data quality) or "review"
    title: str


_ALL = (
    Rule("DQ001", "error", "Unreadable date or timestamp"),
    Rule("DQ002", "error", "Unknown account"),
    Rule("DQ003", "error", "Negative volume or flow"),
    Rule("DQ004", "error", "Unreadable value"),
    Rule("DQ005", "error", "Duplicate row"),
    Rule("WL001", "review", "Read went backwards without a meter change"),
    Rule("WL002", "review", "Long run of estimated reads"),
    Rule("WL003", "review", "Zero consumption on an active account"),
    Rule("WL004", "review", "Consumption spike against the account's history"),
    Rule("WL005", "review", "Customer meter older than policy"),
    Rule("WL006", "review", "Master meter test overdue or outside the accuracy band"),
    Rule("WL007", "review", "Production gap day"),
    Rule("WL008", "review", "Unbilled use with no method"),
    Rule("WL009", "review", "Account in an unknown district"),
    Rule("WL010", "review", "Duplicate read"),
)
RULES: dict[str, Rule] = {r.id: r for r in _ALL}
DATA_RULES = tuple(r.id for r in _ALL if r.severity == "error")
REVIEW_RULES = tuple(r.id for r in _ALL if r.severity == "review")
