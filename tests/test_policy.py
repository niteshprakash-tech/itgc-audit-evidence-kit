import pytest

from itgc_kit.catalogue import Control, load_catalogue
from itgc_kit.policy import db_password_policy, evaluate, host_password_policy, read_login_defs
from itgc_kit.synth import generate


@pytest.fixture(scope="module")
def src(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("src"))


@pytest.fixture(scope="module")
def cat():
    return load_catalogue()


def test_db_profile_fails_min_length_and_lockout(src, cat):
    res = db_password_policy(src["database"], cat)
    results = {r["setting"]: r["result"] for r in res.rows}
    assert results == {"min_length": "FAIL", "max_age_days": "PASS", "history_count": "PASS",
                       "lockout_attempts": "FAIL", "complexity_required": "PASS"}
    assert res.status == "EXCEPTION"
    assert "min_length is 6; baseline requires >= 8" in [r["finding"] for r in res.exceptions]


def test_login_defs_parsed_and_ageing_fails(src, cat):
    assert read_login_defs(src["host"])["PASS_MAX_DAYS"] == "99999"
    res = host_password_policy(src["host"], cat)
    assert {r["setting"] for r in res.exceptions} == {"PASS_MAX_DAYS", "PASS_MIN_DAYS"}
    assert {r["setting"] for r in res.rows if r["result"] == "PASS"} == {"PASS_MIN_LEN", "PASS_WARN_AGE"}


def test_missing_setting_and_non_numeric_value_fail():
    ctl = Control("PWD-09", "Password policy", "t", "o", "database", "db_password_policy",
                  {"min_length": {"op": ">=", "value": 8},
                   "max_age_days": {"op": "<=", "value": 90},
                   "complexity_required": {"op": "==", "value": "Y"}})
    res = evaluate(ctl, {"max_age_days": "UNLIMITED", "complexity_required": "y"})
    by = {r["setting"]: r for r in res.rows}
    assert by["min_length"]["finding"] == "setting not found in source"
    assert by["max_age_days"]["result"] == "FAIL"
    assert by["complexity_required"]["result"] == "PASS"   # case-insensitive Y
