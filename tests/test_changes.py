import sqlite3
from datetime import date

import pytest

from itgc_kit.catalogue import load_catalogue
from itgc_kit.changes import changes_self_approved, changes_without_approval, extract_changes
from itgc_kit.synth import generate


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("src"))["database"]


@pytest.fixture(scope="module")
def cat():
    return load_catalogue()


def test_extract_keeps_only_audit_period(db, cat):
    con = sqlite3.connect(db)
    total = con.execute("SELECT COUNT(*) FROM change_log").fetchone()[0]
    before = con.execute("SELECT COUNT(*) FROM change_log WHERE changed_at < '2026-01-01'").fetchone()[0]
    con.close()
    rows = extract_changes(db, cat.period_start, cat.period_end)
    assert before > 0 and len(rows) == total - before
    assert all("2026-01-01" <= r["changed_at"][:10] <= "2026-12-31" for r in rows)
    assert [r["changed_at"] for r in rows] == sorted(r["changed_at"] for r in rows)


def test_extract_period_end_is_inclusive(db):
    rows = extract_changes(db, date(2026, 3, 14), date(2026, 3, 14))
    assert [r["change_id"] for r in rows] == ["CHG9001"]   # 21:40 on the end date still counts


def test_unapproved_changes_flagged(db, cat):
    res = changes_without_approval(db, cat)
    found = {r["change_id"]: r["finding"] for r in res.exceptions}
    assert found == {"CHG9001": "no change ticket",
                     "CHG9002": "ticket status PENDING, not APPROVED; no approver recorded"}


def test_self_approved_change_flagged(db, cat):
    res = changes_self_approved(db, cat)
    assert [r["change_id"] for r in res.exceptions] == ["CHG9003"]
    assert len(res.rows) == len(changes_without_approval(db, cat).rows)  # same population
