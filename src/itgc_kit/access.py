"""User-access review on the application database (controls UAR-01..03).

Every query reads the database as it stands at collection time; the
reference date is the end of the audit period from the catalogue, so a rerun
of the same evidence gives the same answer.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime
from pathlib import Path

from .catalogue import Catalogue
from .evidence import CheckResult

# Last *successful* login comes from login_events, not users.last_login: the
# event table is what the application writes on each login, so it is the
# stronger evidence. users.last_login is shown alongside for comparison.
_USERS_SQL = """
SELECT u.username, u.full_name, u.account_type, u.status, u.created_on,
       u.last_login,
       (SELECT MAX(e.login_at) FROM login_events e
         WHERE e.user_id = u.user_id AND e.success = 1) AS last_success,
       (SELECT GROUP_CONCAT(x.role_code) FROM user_roles x
         WHERE x.user_id = u.user_id) AS roles
FROM users u
ORDER BY u.username
"""


def _connect(db: Path | str) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{Path(db)}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def _users(db: Path | str) -> list[dict]:
    con = _connect(db)
    try:
        rows = [dict(r) for r in con.execute(_USERS_SQL)]
    finally:
        con.close()
    for r in rows:  # GROUP_CONCAT order is not guaranteed; sort for stable evidence
        r["roles"] = ",".join(sorted((r["roles"] or "").split(","))) if r["roles"] else ""
    return rows


def _days_since(ts: str | None, as_of: date) -> int | None:
    if ts is None:
        return None
    return (as_of - datetime.strptime(ts[:10], "%Y-%m-%d").date()).days


def dormant_accounts(db: Path | str, cat: Catalogue) -> CheckResult:
    """UAR-01: ACTIVE accounts with no successful login for ``dormant_days``.

    An account that has never logged in counts as dormant once it is older
    than the dormancy period (a new joiner gets the same grace period).
    DISABLED and LOCKED accounts are out of scope: they cannot log in.
    """
    control = cat.by_check("db_dormant_accounts")
    limit = control.thresholds["dormant_days"]
    as_of = cat.period_end
    res = CheckResult(control.id, control.check, control.title,
                      ["username", "account_type", "roles", "created_on",
                       "last_successful_login", "days_since_login", "finding"])
    for u in _users(db):
        if u["status"] != "ACTIVE":
            continue
        days = _days_since(u["last_success"], as_of)
        if days is None:
            age = _days_since(u["created_on"], as_of)
            if age is None or age < limit:
                continue
            finding = f"never logged in; account {age} days old"
        elif days >= limit:
            finding = f"no successful login for {days} days (limit {limit})"
        else:
            continue
        res.rows.append({"username": u["username"], "account_type": u["account_type"],
                         "roles": u["roles"] or "", "created_on": u["created_on"],
                         "last_successful_login": u["last_success"] or "",
                         "days_since_login": "" if days is None else days,
                         "finding": finding})
    return res


def privileged_accounts(db: Path | str, cat: Catalogue) -> CheckResult:
    """UAR-02: every ACTIVE holder of a privileged role (the population for the
    periodic review); generic and service accounts holding one are exceptions."""
    control = cat.by_check("db_privileged_accounts")
    con = _connect(db)
    try:
        privileged = {r[0] for r in con.execute(
            "SELECT role_code FROM roles WHERE privileged = 1")}
    finally:
        con.close()
    res = CheckResult(control.id, control.check, control.title,
                      ["username", "full_name", "account_type", "privileged_roles",
                       "last_successful_login", "finding"])
    for u in _users(db):
        roles = set((u["roles"] or "").split(",")) & privileged
        if u["status"] != "ACTIVE" or not roles:
            continue
        finding = ""
        if u["account_type"] != "named":
            finding = (f"{u['account_type']} account holds privileged role(s); "
                       "no individual is accountable")
        res.rows.append({"username": u["username"], "full_name": u["full_name"] or "",
                         "account_type": u["account_type"],
                         "privileged_roles": ",".join(sorted(roles)),
                         "last_successful_login": u["last_success"] or "",
                         "finding": finding})
    return res


def generic_accounts(db: Path | str, cat: Catalogue) -> CheckResult:
    """UAR-03: ACTIVE generic/service accounts, plus any account whose name
    looks generic (matches a catalogue pattern) even if typed as 'named'.
    Each one needs a documented owner and justification, so each is listed
    as an exception."""
    control = cat.by_check("db_generic_accounts")
    patterns = [p.lower() for p in control.thresholds["name_patterns"]]
    res = CheckResult(control.id, control.check, control.title,
                      ["username", "account_type", "roles", "matched_pattern",
                       "last_successful_login", "finding"])
    for u in _users(db):
        if u["status"] != "ACTIVE":
            continue
        matched = next((p for p in patterns if p in u["username"].lower()), "")
        if u["account_type"] == "named" and not matched:
            continue
        reasons = []
        if u["account_type"] != "named":
            reasons.append(f"{u['account_type']} account")
        if matched:
            reasons.append(f"name matches '{matched}'")
        if u["last_success"]:
            reasons.append("used to log in")
        res.rows.append({"username": u["username"], "account_type": u["account_type"],
                         "roles": u["roles"] or "", "matched_pattern": matched,
                         "last_successful_login": u["last_success"] or "",
                         "finding": "; ".join(reasons) + "; owner and justification required"})
    return res


def run_access_review(db: Path | str, cat: Catalogue) -> list[CheckResult]:
    return [dormant_accounts(db, cat), privileged_accounts(db, cat),
            generic_accounts(db, cat)]
