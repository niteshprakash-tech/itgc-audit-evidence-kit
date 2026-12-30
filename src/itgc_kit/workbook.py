"""Run every control in the catalogue and write the evidence pack.

Output folder layout:

    evidence/
      UAR-01_db_dormant_accounts.csv     one CSV per control (full population)
      ...
      itgc_evidence.xlsx                 "Control map" + "Run info" + one sheet per control

The control map is what an auditor reads first: one line per control with its
objective, the evidence file and sheet that support it, the population size,
the exception count and PASS/EXCEPTION. The run-info sheet records the audit
period and a SHA-256 of each source, so the evidence can be tied back to the
exact files it was taken from.
"""

from __future__ import annotations

import csv
import hashlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from . import access, changes, host, policy, sod
from .catalogue import Catalogue, Control
from .evidence import CheckResult

# check name -> (function, which source it reads)
RUNNERS: dict[str, tuple[Callable[[Path, Catalogue], CheckResult], str]] = {
    "db_dormant_accounts": (access.dormant_accounts, "database"),
    "db_privileged_accounts": (access.privileged_accounts, "database"),
    "db_generic_accounts": (access.generic_accounts, "database"),
    "host_stale_accounts": (host.stale_accounts, "host"),
    "host_uid0_accounts": (host.uid0_accounts, "host"),
    "host_sudo_accounts": (host.sudo_accounts, "host"),
    "db_password_policy": (policy.db_password_policy, "database"),
    "host_password_policy": (policy.host_password_policy, "host"),
    "changes_without_approval": (changes.changes_without_approval, "database"),
    "changes_self_approved": (changes.changes_self_approved, "database"),
    "sod_conflicts": (sod.sod_conflicts, "database"),
}

MAP_COLUMNS = ["control_id", "area", "title", "objective", "source", "evidence_csv",
               "evidence_sheet", "population", "exceptions", "status"]
XLSX_NAME = "itgc_evidence.xlsx"
_EXCEPTION_FILL = PatternFill("solid", fgColor="F8D7DA")


@dataclass
class Collected:
    control: Control
    result: CheckResult
    csv_name: str


def run_all(cat: Catalogue, db: Path | str, host_root: Path | str) -> list[Collected]:
    """Run each control's check against its source, in catalogue order."""
    sources = {"database": Path(db), "host": Path(host_root)}
    out = []
    for c in cat.controls:
        fn, src = RUNNERS[c.check]
        out.append(Collected(c, fn(sources[src], cat), f"{c.id}_{c.check}.csv"))
    return out


def write_csv(path: Path, result: CheckResult) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=result.columns, extrasaction="ignore")
        w.writeheader()
        w.writerows(result.rows)


def control_map(collected: list[Collected]) -> list[dict]:
    return [{"control_id": c.control.id, "area": c.control.area, "title": c.control.title,
             "objective": c.control.objective, "source": c.control.source,
             "evidence_csv": c.csv_name, "evidence_sheet": c.control.id,
             "population": len(c.result.rows), "exceptions": len(c.result.exceptions),
             "status": c.result.status} for c in collected]


def sha256(path: Path) -> str:
    """Hash of a file, or of every file under a folder (sorted by path)."""
    h = hashlib.sha256()
    files = sorted(p for p in path.rglob("*") if p.is_file()) if path.is_dir() else [path]
    for p in files:
        if path.is_dir():
            h.update(str(p.relative_to(path)).encode())
        h.update(p.read_bytes())
    return h.hexdigest()


def _sheet(wb: Workbook, title: str, columns: list[str], rows: list[dict],
           highlight: str | None = None) -> None:
    ws = wb.create_sheet(title)
    ws.append(columns)
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for r in rows:
        ws.append([r.get(col, "") for col in columns])
        if highlight and r.get(highlight) not in ("", "PASS", None):
            for cell in ws[ws.max_row]:
                cell.fill = _EXCEPTION_FILL
    ws.freeze_panes = "A2"
    for i, col in enumerate(columns, start=1):
        width = max([len(col)] + [len(str(r.get(col, ""))) for r in rows])
        ws.column_dimensions[ws.cell(1, i).column_letter].width = min(width + 2, 60)


def write_evidence(cat: Catalogue, db: Path | str, host_root: Path | str,
                   out_dir: Path | str, collected_at: datetime | None = None) -> list[Collected]:
    """Collect everything and write the CSVs and the workbook into ``out_dir``."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    collected = run_all(cat, db, host_root)
    for c in collected:
        write_csv(out / c.csv_name, c.result)

    cmap = control_map(collected)
    write_csv(out / "control_map.csv",
              CheckResult("MAP", "control_map", "Control map", MAP_COLUMNS, cmap))

    wb = Workbook()
    wb.remove(wb.active)
    _sheet(wb, "Control map", MAP_COLUMNS, cmap, highlight="status")
    stamp = (collected_at or datetime.now()).strftime("%Y-%m-%d %H:%M:%S")
    info = [
        {"item": "audit_period", "value": f"{cat.period_start} to {cat.period_end}"},
        {"item": "collected_at", "value": stamp},
        {"item": "database", "value": str(db)},
        {"item": "database_sha256", "value": sha256(Path(db))},
        {"item": "host_snapshot", "value": str(host_root)},
        {"item": "host_snapshot_sha256", "value": sha256(Path(host_root))},
        {"item": "controls", "value": len(collected)},
        {"item": "controls_with_exceptions",
         "value": sum(1 for c in collected if c.result.exceptions)},
    ]
    _sheet(wb, "Run info", ["item", "value"], info)
    for c in collected:
        _sheet(wb, c.control.id, c.result.columns, c.result.rows, highlight="finding")
    wb.save(out / XLSX_NAME)
    return collected
