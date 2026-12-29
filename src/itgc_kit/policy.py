"""Password-policy checks (controls PWD-01 and PWD-02).

The baseline lives in the control catalogue as ``setting: {op, value}``. Each
setting becomes one evidence row with the actual value, the expected rule and
PASS/FAIL, so the workbook shows every setting that was tested, not only the
failures. A setting missing from the source is a failure: an auditor cannot
accept "not configured" as compliant.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from .catalogue import Catalogue, Control
from .evidence import CheckResult

COLUMNS = ["setting", "actual", "rule", "result", "finding"]


def _compare(actual: str, op: str, expected: Any) -> bool:
    """Numeric comparison when both sides are numbers, string equality otherwise."""
    try:
        a, e = float(actual), float(expected)
    except (TypeError, ValueError):
        if op != "==":
            return False  # an ordering rule on a non-number cannot pass
        return str(actual).strip().upper() == str(expected).strip().upper()
    return {">=": a >= e, "<=": a <= e, "==": a == e}[op]


def evaluate(control: Control, settings: dict[str, str]) -> CheckResult:
    """Compare actual ``settings`` with the control's baseline thresholds."""
    res = CheckResult(control.id, control.check, control.title, COLUMNS)
    for name, rule in control.thresholds.items():
        op, expected = rule["op"], rule["value"]
        actual = settings.get(name)
        rule_text = f"{op} {expected}"
        if actual is None:
            ok, finding = False, "setting not found in source"
        else:
            ok = _compare(actual, op, expected)
            finding = "" if ok else f"{name} is {actual}; baseline requires {rule_text}"
        res.rows.append({"setting": name, "actual": "" if actual is None else actual,
                         "rule": rule_text, "result": "PASS" if ok else "FAIL",
                         "finding": finding})
    return res


def read_db_profile(db: Path | str) -> dict[str, str]:
    con = sqlite3.connect(f"file:{Path(db)}?mode=ro", uri=True)
    try:
        return {k: str(v) for k, v in con.execute("SELECT setting, value FROM password_profile")}
    finally:
        con.close()


def read_login_defs(host_root: Path | str) -> dict[str, str]:
    """``KEY value`` pairs from etc/login.defs; comments and blank lines skipped."""
    out = {}
    for line in (Path(host_root) / "etc" / "login.defs").read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(None, 1)
        if len(parts) == 2:
            out[parts[0]] = parts[1].strip()
    return out


def db_password_policy(db: Path | str, cat: Catalogue) -> CheckResult:
    """PWD-01: application password profile against the baseline."""
    return evaluate(cat.by_check("db_password_policy"), read_db_profile(db))


def host_password_policy(host_root: Path | str, cat: Catalogue) -> CheckResult:
    """PWD-02: login.defs ageing and length settings against the baseline."""
    return evaluate(cat.by_check("host_password_policy"), read_login_defs(host_root))
