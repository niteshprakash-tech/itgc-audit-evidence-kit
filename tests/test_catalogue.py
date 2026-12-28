import copy
from datetime import date

import pytest
import yaml

from itgc_kit.catalogue import CatalogueError, default_catalogue_path, load_catalogue, parse_catalogue


@pytest.fixture
def raw():
    return yaml.safe_load(default_catalogue_path().read_text())


def test_packaged_catalogue_loads():
    cat = load_catalogue()
    assert cat.period_start == date(2026, 1, 1) and cat.period_end == date(2026, 12, 31)
    assert len(cat.controls) == 11
    assert cat.get("UAR-01").thresholds["dormant_days"] == 90
    assert cat.by_check("sod_conflicts").id == "SOD-01"
    with pytest.raises(KeyError):
        cat.get("XYZ-99")


def test_all_problems_reported_together(raw):
    bad = copy.deepcopy(raw)
    bad["controls"][1]["id"] = "UAR-01"                       # duplicate
    bad["controls"][0]["thresholds"]["dormant_days"] = -5      # not positive
    bad["controls"][2]["source"] = "mainframe"                 # unknown source
    del bad["controls"][3]["objective"]                        # missing field
    with pytest.raises(CatalogueError) as e:
        parse_catalogue(bad)
    msgs = "\n".join(e.value.problems)
    assert len(e.value.problems) == 4
    assert "duplicate id" in msgs and "positive integer" in msgs
    assert "source must be one of" in msgs and "missing objective" in msgs


def test_unknown_check_and_missing_threshold(raw):
    bad = copy.deepcopy(raw)
    bad["controls"][0]["check"] = "magic"
    bad["controls"][-1]["thresholds"] = {}                     # sod without conflicts
    with pytest.raises(CatalogueError) as e:
        parse_catalogue(bad)
    assert any("unknown check 'magic'" in p for p in e.value.problems)
    assert any("'conflicts' is required" in p for p in e.value.problems)


@pytest.mark.parametrize("rule", [{"op": ">", "value": 8}, {"value": 8}, 8])
def test_policy_rules_need_valid_operator(raw, rule):
    bad = copy.deepcopy(raw)
    pwd = next(c for c in bad["controls"] if c["id"] == "PWD-01")
    pwd["thresholds"]["min_length"] = rule
    with pytest.raises(CatalogueError, match="min_length"):
        parse_catalogue(bad)


def test_period_must_be_ordered(raw):
    bad = copy.deepcopy(raw)
    bad["audit_period"]["start"] = date(2027, 1, 1)
    with pytest.raises(CatalogueError, match="after end"):
        parse_catalogue(bad)
