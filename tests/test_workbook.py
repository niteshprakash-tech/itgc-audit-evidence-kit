import csv
import sqlite3

import pytest
from openpyxl import load_workbook

from itgc_kit.catalogue import load_catalogue
from itgc_kit.cli import main
from itgc_kit.synth import generate
from itgc_kit.workbook import RUNNERS, XLSX_NAME, write_evidence

EXPECTED_STATUS = {
    "UAR-01": "EXCEPTION", "UAR-02": "EXCEPTION", "UAR-03": "EXCEPTION",
    "HOST-01": "EXCEPTION", "HOST-02": "EXCEPTION", "HOST-03": "EXCEPTION",
    "PWD-01": "EXCEPTION", "PWD-02": "EXCEPTION",
    "CHG-01": "EXCEPTION", "CHG-02": "EXCEPTION", "SOD-01": "EXCEPTION",
}


@pytest.fixture(scope="module")
def pack(tmp_path_factory):
    base = tmp_path_factory.mktemp("run")
    src = generate(base / "sources")
    cat = load_catalogue()
    collected = write_evidence(cat, src["database"], src["host"], base / "evidence")
    return base / "evidence", collected, cat


def test_every_catalogue_check_has_a_runner():
    assert {c.check for c in load_catalogue().controls} <= RUNNERS.keys()


def test_workbook_has_control_map_run_info_and_one_sheet_per_control(pack):
    out, collected, cat = pack
    wb = load_workbook(out / XLSX_NAME)
    assert wb.sheetnames == ["Control map", "Run info"] + [c.id for c in cat.controls]
    rows = list(wb["Control map"].iter_rows(values_only=True))
    header, body = rows[0], rows[1:]
    assert header[0] == "control_id" and len(body) == len(cat.controls)
    by_id = {r[0]: dict(zip(header, r)) for r in body}
    for c in collected:
        m = by_id[c.control.id]
        # the map's counts must match the rows actually on the evidence sheet
        assert m["population"] == wb[c.control.id].max_row - 1 == len(c.result.rows)
        assert m["exceptions"] == len(c.result.exceptions)
        assert m["evidence_csv"] == c.csv_name and (out / c.csv_name).exists()


def test_csv_matches_sheet_and_statuses(pack):
    out, collected, _ = pack
    assert {c.control.id: c.result.status for c in collected} == EXPECTED_STATUS
    sod = next(c for c in collected if c.control.id == "SOD-01")
    with (out / sod.csv_name).open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == len(sod.result.rows)
    assert {r["username"] for r in rows if r["finding"]} == {"u.makerchk", "u.devapprv"}


def test_run_info_hash_changes_when_source_changes(tmp_path):
    src = generate(tmp_path / "sources")
    cat = load_catalogue()

    def db_hash(out):
        write_evidence(cat, src["database"], src["host"], out)
        ws = load_workbook(out / XLSX_NAME)["Run info"]
        return dict(ws.iter_rows(min_row=2, values_only=True))["database_sha256"]

    first = db_hash(tmp_path / "e1")
    assert first == db_hash(tmp_path / "e2")             # same source, same hash
    con = sqlite3.connect(src["database"])
    con.execute("UPDATE password_profile SET value='8' WHERE setting='min_length'")
    con.commit()
    con.close()
    assert db_hash(tmp_path / "e3") != first


def test_cli_demo_writes_pack_and_exits_1_on_exceptions(tmp_path, capsys):
    rc = main(["collect", "--demo", "--out", str(tmp_path / "ev")])
    out = capsys.readouterr().out
    assert rc == 1
    assert (tmp_path / "ev" / XLSX_NAME).exists()
    assert "11 controls, 11 with exceptions" in out


def test_cli_rejects_missing_sources(tmp_path, capsys):
    assert main(["collect", "--out", str(tmp_path)]) == 2
    assert main(["collect", "--db", str(tmp_path / "nope.db"), "--host", str(tmp_path),
                 "--out", str(tmp_path / "ev")]) == 2
    assert "not found" in capsys.readouterr().err
