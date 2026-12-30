"""Segregation-of-duties check (control SOD-01).

The conflict matrix in the catalogue is a list of role pairs that one person
must not hold together, e.g. MAKER and CHECKER: whoever enters a payment must
not be able to authorise it too. The population is every ACTIVE user holding
at least one role that appears in the matrix; a user is an exception when
they hold both roles of any pair. Pairs are unordered, and role codes are
compared case-insensitively.
"""

from __future__ import annotations

from pathlib import Path

from .access import _users
from .catalogue import Catalogue
from .evidence import CheckResult

COLUMNS = ["username", "full_name", "account_type", "roles", "conflicting_pairs", "finding"]


def normalise_matrix(pairs: list[list[str]]) -> list[tuple[str, str]]:
    """Upper-case each pair, sort it, and drop duplicates (order kept)."""
    out: list[tuple[str, str]] = []
    for a, b in pairs:
        pair = tuple(sorted((a.strip().upper(), b.strip().upper())))
        if pair not in out:
            out.append(pair)
    return out


def conflicts_for(roles: set[str], matrix: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """The pairs from ``matrix`` that ``roles`` hold both halves of."""
    held = {r.upper() for r in roles}
    return [p for p in matrix if p[0] in held and p[1] in held]


def sod_conflicts(db: Path | str, cat: Catalogue) -> CheckResult:
    control = cat.by_check("sod_conflicts")
    matrix = normalise_matrix(control.thresholds["conflicts"])
    in_matrix = {r for pair in matrix for r in pair}
    res = CheckResult(control.id, control.check, control.title, COLUMNS)
    for u in _users(db):
        roles = {r for r in (u["roles"] or "").split(",") if r}
        if u["status"] != "ACTIVE" or not ({r.upper() for r in roles} & in_matrix):
            continue
        hits = conflicts_for(roles, matrix)
        res.rows.append({
            "username": u["username"], "full_name": u["full_name"] or "",
            "account_type": u["account_type"], "roles": ",".join(sorted(roles)),
            "conflicting_pairs": "; ".join(f"{a}+{b}" for a, b in hits),
            "finding": (f"holds {len(hits)} conflicting role pair(s)" if hits else ""),
        })
    return res


def run_sod_review(db: Path | str, cat: Catalogue) -> list[CheckResult]:
    return [sod_conflicts(db, cat)]
