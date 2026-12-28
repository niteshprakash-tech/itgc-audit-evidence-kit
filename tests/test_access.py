import dataclasses
import sqlite3

import pytest

from itgc_kit.access import dormant_accounts, generic_accounts, privileged_accounts
from itgc_kit.catalogue import load_catalogue
from itgc_kit.synth import generate


@pytest.fixture(scope="module")
def db(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("src"))["database"]


@pytest.fixture(scope="module")
def cat():
    return load_catalogue()


def test_dormant_finds_planted_accounts_only(db, cat):
    res = dormant_accounts(db, cat)
    assert res.control_id == "UAR-01" and res.status == "EXCEPTION"
    by_user = {r["username"]: r for r in res.rows}
    # u.leaver has 300 idle days but is DISABLED, so it is out of scope
    assert set(by_user) == {"testuser1", "u.dormant1", "u.dormant2"}
    assert by_user["u.dormant1"]["days_since_login"] == 120
    assert by_user["u.dormant2"]["finding"].startswith("never logged in")


def test_dormant_threshold_comes_from_catalogue(db, cat):
    ctl = cat.get("UAR-01")
    stricter = dataclasses.replace(
        cat, controls=tuple(dataclasses.replace(c, thresholds={"dormant_days": 30})
                            if c.id == ctl.id else c for c in cat.controls))
    loose = len(dormant_accounts(db, cat).rows)
    strict = dormant_accounts(db, stricter).rows
    assert len(strict) > loose
    assert all(r["days_since_login"] == "" or r["days_since_login"] >= 30 for r in strict)


def test_dormant_uses_login_events_not_user_column(tmp_path, cat):
    # If users.last_login is tampered with to look recent, the event log still wins.
    db = generate(tmp_path)["database"]
    con = sqlite3.connect(db)
    con.execute("UPDATE users SET last_login = '2026-12-30 10:00:00' WHERE username = 'u.dormant1'")
    con.commit()
    con.close()
    assert "u.dormant1" in {r["username"] for r in dormant_accounts(db, cat).rows}


def test_privileged_population_and_exceptions(db, cat):
    res = privileged_accounts(db, cat)
    assert {r["username"] for r in res.rows} == {"admin", "batchuser", "u.dba1"}
    assert {r["username"] for r in res.exceptions} == {"admin", "batchuser"}
    admin = next(r for r in res.rows if r["username"] == "admin")
    assert admin["privileged_roles"] == "SYS_ADMIN,USER_ADMIN"


def test_generic_accounts_by_type_and_name_pattern(db, cat):
    res = generic_accounts(db, cat)
    rows = {r["username"]: r for r in res.rows}
    assert set(rows) == {"admin", "batchuser", "testuser1"}
    assert rows["testuser1"]["matched_pattern"] == "test"
    assert rows["batchuser"]["matched_pattern"] == ""
    assert len(res.exceptions) == 3
