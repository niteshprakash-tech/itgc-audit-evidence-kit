import dataclasses
import sqlite3

import pytest

from itgc_kit.catalogue import load_catalogue
from itgc_kit.sod import conflicts_for, normalise_matrix, sod_conflicts
from itgc_kit.synth import generate


@pytest.fixture()
def db(tmp_path):
    return generate(tmp_path)["database"]


@pytest.fixture(scope="module")
def cat():
    return load_catalogue()


def test_matrix_pairs_are_unordered_and_case_insensitive():
    m = normalise_matrix([["maker", "CHECKER"], ["Checker", "Maker"], ["DBA", "DEVELOPER"]])
    assert m == [("CHECKER", "MAKER"), ("DBA", "DEVELOPER")]
    assert conflicts_for({"Maker", "checker", "TELLER"}, m) == [("CHECKER", "MAKER")]
    assert conflicts_for({"MAKER", "DBA"}, m) == []


def test_planted_conflicts_found(db, cat):
    res = sod_conflicts(db, cat)
    assert res.control_id == "SOD-01" and res.status == "EXCEPTION"
    found = {r["username"]: r["conflicting_pairs"] for r in res.exceptions}
    assert found == {"u.makerchk": "CHECKER+MAKER",
                     "u.devapprv": "CHANGE_APPROVER+DEVELOPER"}


def test_population_is_active_holders_of_matrix_roles(db, cat):
    res = sod_conflicts(db, cat)
    users = {r["username"] for r in res.rows}
    assert "u.dba1" in users            # DBA alone is in scope but clean
    assert "u.leaver" not in users      # DISABLED
    # SYS_ADMIN+USER_ADMIN is not a pair in the matrix, so admin is not an exception
    assert next(r for r in res.rows if r["username"] == "admin")["finding"] == ""
    assert all(r["finding"] == "" for r in res.rows
               if r["username"] not in {"u.makerchk", "u.devapprv"})


def test_conflict_from_new_grant_and_disabled_user_ignored(db, cat):
    con = sqlite3.connect(db)
    uid = con.execute("SELECT user_id FROM users WHERE username='u.dba1'").fetchone()[0]
    con.execute("INSERT INTO user_roles VALUES (?, 'DEVELOPER', '2026-06-01', 'u.useradm')", (uid,))
    con.execute("UPDATE users SET status='DISABLED' WHERE username='u.makerchk'")
    con.commit()
    con.close()
    found = {r["username"]: r["conflicting_pairs"] for r in sod_conflicts(db, cat).exceptions}
    assert found == {"u.dba1": "DBA+DEVELOPER", "u.devapprv": "CHANGE_APPROVER+DEVELOPER"}


def test_matrix_comes_from_catalogue(db, cat):
    c = cat.by_check("sod_conflicts")
    narrow = dataclasses.replace(c, thresholds={"conflicts": [["MAKER", "CHECKER"]]})
    cat2 = dataclasses.replace(cat, controls=tuple(narrow if x is c else x for x in cat.controls))
    assert [r["username"] for r in sod_conflicts(db, cat2).exceptions] == ["u.makerchk"]
