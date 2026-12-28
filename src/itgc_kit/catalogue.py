"""Load and validate the ITGC control catalogue (YAML).

Validation collects every problem it finds and reports them together, so a
broken catalogue is fixed in one pass instead of one error at a time.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from importlib import resources
from pathlib import Path
from typing import Any

import yaml

ID_PATTERN = re.compile(r"^[A-Z]{2,5}-\d{2}$")
SOURCES = {"database", "host"}
COMPARISON_OPS = {">=", "<=", "=="}

# Threshold keys each check needs. A check missing here is unknown.
CHECKS: dict[str, set[str]] = {
    "db_dormant_accounts": {"dormant_days"},
    "db_privileged_accounts": set(),
    "db_generic_accounts": {"name_patterns"},
    "host_stale_accounts": {"stale_days"},
    "host_uid0_accounts": set(),
    "host_sudo_accounts": set(),
    "db_password_policy": set(),     # any settings, each {op, value}
    "host_password_policy": set(),   # any settings, each {op, value}
    "changes_without_approval": set(),
    "changes_self_approved": set(),
    "sod_conflicts": {"conflicts"},
}
POLICY_CHECKS = {"db_password_policy", "host_password_policy"}


class CatalogueError(ValueError):
    """Raised with the full list of problems in a catalogue."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("invalid control catalogue:\n  - " + "\n  - ".join(problems))


@dataclass(frozen=True)
class Control:
    id: str
    area: str
    title: str
    objective: str
    source: str
    check: str
    thresholds: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Catalogue:
    period_start: date
    period_end: date
    controls: tuple[Control, ...]

    def get(self, control_id: str) -> Control:
        for c in self.controls:
            if c.id == control_id:
                return c
        raise KeyError(control_id)

    def by_check(self, check: str) -> Control:
        for c in self.controls:
            if c.check == check:
                return c
        raise KeyError(check)


def default_catalogue_path() -> Path:
    return Path(str(resources.files("itgc_kit") / "data" / "controls.yaml"))


def load_catalogue(path: Path | str | None = None) -> Catalogue:
    """Read a catalogue file (the packaged one by default) and validate it."""
    p = Path(path) if path else default_catalogue_path()
    return parse_catalogue(yaml.safe_load(p.read_text()))


def parse_catalogue(raw: Any) -> Catalogue:
    problems: list[str] = []
    if not isinstance(raw, dict):
        raise CatalogueError(["top level must be a mapping"])

    start = end = None
    period = raw.get("audit_period")
    if not isinstance(period, dict):
        problems.append("audit_period with start and end is required")
    else:
        start, end = period.get("start"), period.get("end")
        if not isinstance(start, date) or not isinstance(end, date):
            problems.append("audit_period start/end must be dates (YYYY-MM-DD)")
            start = end = None
        elif start > end:
            problems.append(f"audit_period start {start} is after end {end}")

    items = raw.get("controls")
    if not isinstance(items, list) or not items:
        problems.append("controls must be a non-empty list")
        items = []

    controls: list[Control] = []
    seen: set[str] = set()
    for n, item in enumerate(items, start=1):
        where = f"control #{n}"
        if not isinstance(item, dict):
            problems.append(f"{where}: must be a mapping")
            continue
        cid = item.get("id")
        if isinstance(cid, str):
            where = cid
        missing = [k for k in ("id", "area", "title", "objective", "source", "check")
                   if not item.get(k)]
        if missing:
            problems.append(f"{where}: missing {', '.join(missing)}")
            continue
        if not ID_PATTERN.match(cid):
            problems.append(f"{cid}: id must look like ABC-01")
        if cid in seen:
            problems.append(f"{cid}: duplicate id")
        seen.add(cid)
        if item["source"] not in SOURCES:
            problems.append(f"{cid}: source must be one of {sorted(SOURCES)}")
        check = item["check"]
        thresholds = item.get("thresholds") or {}
        if not isinstance(thresholds, dict):
            problems.append(f"{cid}: thresholds must be a mapping")
            thresholds = {}
        if check not in CHECKS:
            problems.append(f"{cid}: unknown check '{check}'")
        else:
            problems += _check_thresholds(cid, check, thresholds)
        controls.append(Control(cid, item["area"], item["title"], item["objective"],
                                item["source"], check, dict(thresholds)))

    if problems:
        raise CatalogueError(problems)
    return Catalogue(start, end, tuple(controls))


def _check_thresholds(cid: str, check: str, t: dict) -> list[str]:
    out = [f"{cid}: threshold '{k}' is required for {check}"
           for k in sorted(CHECKS[check] - t.keys())]
    for key in ("dormant_days", "stale_days"):
        if key in t and (not isinstance(t[key], int) or isinstance(t[key], bool) or t[key] <= 0):
            out.append(f"{cid}: {key} must be a positive integer")
    if "name_patterns" in t and not (isinstance(t["name_patterns"], list) and t["name_patterns"]):
        out.append(f"{cid}: name_patterns must be a non-empty list")
    if "conflicts" in t:
        pairs = t["conflicts"]
        if not isinstance(pairs, list) or not pairs or not all(
                isinstance(p, list) and len(p) == 2 and p[0] != p[1] for p in pairs):
            out.append(f"{cid}: conflicts must be a list of [role, other_role] pairs")
    if check in POLICY_CHECKS:
        if not t:
            out.append(f"{cid}: at least one policy setting is required")
        for name, rule in t.items():
            if not (isinstance(rule, dict) and rule.get("op") in COMPARISON_OPS and "value" in rule):
                out.append(f"{cid}: setting '{name}' needs op (one of >=, <=, ==) and value")
    return out
