"""Change-management checks (controls CHG-01 and CHG-02).

The extract is every change_log row whose timestamp falls inside the audit
period (both ends inclusive, whole days). Both controls test that same
population, so the workbook shows the auditor exactly which changes were in
scope and which were left out because they fall outside the period.
"""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from .catalogue import Catalogue
from .evidence import CheckResult

COLUMNS = ["change_id", "object_name", "change_type", "changed_by", "changed_at",
           "ticket_id", "ticket_status", "approved_by", "finding"]


def extract_changes(db: Path | str, start: date, end: date) -> list[dict]:
    """Changes made between ``start`` and ``end`` inclusive, oldest first."""
    con = sqlite3.connect(f"file:{Path(db)}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT * FROM change_log WHERE substr(changed_at, 1, 10) BETWEEN ? AND ? "
            "ORDER BY changed_at, change_id", (start.isoformat(), end.isoformat()))
        return [{k: ("" if r[k] is None else r[k]) for k in r.keys()} for r in rows]
    finally:
        con.close()


def _result(cat: Catalogue, check: str) -> CheckResult:
    c = cat.by_check(check)
    return CheckResult(c.id, c.check, c.title, COLUMNS)


def changes_without_approval(db: Path | str, cat: Catalogue) -> CheckResult:
    """CHG-01: a change needs a ticket, the ticket must be APPROVED, and the
    approver must be recorded."""
    res = _result(cat, "changes_without_approval")
    for ch in extract_changes(db, cat.period_start, cat.period_end):
        problems = []
        if not ch["ticket_id"]:
            problems.append("no change ticket")
        elif ch["ticket_status"] != "APPROVED":
            problems.append(f"ticket status {ch['ticket_status'] or 'blank'}, not APPROVED")
        if ch["ticket_id"] and not ch["approved_by"]:
            problems.append("no approver recorded")
        res.rows.append({**ch, "finding": "; ".join(problems)})
    return res


def changes_self_approved(db: Path | str, cat: Catalogue) -> CheckResult:
    """CHG-02: the approver must not be the person who made the change
    (compared case-insensitively, since user IDs are often typed by hand)."""
    res = _result(cat, "changes_self_approved")
    for ch in extract_changes(db, cat.period_start, cat.period_end):
        same = ch["approved_by"] and \
            ch["approved_by"].strip().lower() == ch["changed_by"].strip().lower()
        res.rows.append({**ch, "finding": "changed and approved by the same user" if same else ""})
    return res


def run_change_review(db: Path | str, cat: Catalogue) -> list[CheckResult]:
    return [changes_without_approval(db, cat), changes_self_approved(db, cat)]
