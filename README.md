# itgc-audit-evidence-kit

[![CI](https://github.com/niteshprakash-tech/itgc-audit-evidence-kit/actions/workflows/ci.yml/badge.svg)](https://github.com/niteshprakash-tech/itgc-audit-evidence-kit/actions/workflows/ci.yml)

A small Python kit that gathers IT general-controls (ITGC) evidence from an
application database and a Linux host and packages it the way an IT auditor
asks for it. Eleven controls are defined in a YAML catalogue (control ID,
objective, thresholds): user-access review (dormant, privileged and
shared/generic accounts), Linux account checks (stale passwords, UID 0, sudo
rights), password-policy settings in the database profile and
`/etc/login.defs`, a change-log extract (no approved ticket, self-approved
changes) and segregation-of-duties conflicts from a conflict matrix. Each
check returns its **full population** with the exceptions marked, and the kit
writes one CSV per control plus an XLSX workbook whose first sheet is a
**control-to-evidence map**: control, objective, evidence file and sheet,
population size, exception count, PASS/EXCEPTION. A "Run info" sheet records
the audit period and a SHA-256 of each source file so the evidence can be tied
back to exactly what it was taken from.

All users, hosts and records are **synthetic**, generated from a seed by the
project, with known exceptions planted so every control has something to find.
No real bank, customer or employee data.

## Quick start

```bash
git clone https://github.com/niteshprakash-tech/itgc-audit-evidence-kit
cd itgc-audit-evidence-kit
python -m venv .venv && . .venv/bin/activate
pip install ".[test]"

# generate the synthetic sources and collect evidence in one go
itgc-kit collect --demo --out evidence

# or in two steps, the way you would point it at real extracts
itgc-kit generate sources --seed 42
itgc-kit collect --db sources/app.db --host sources/host --out evidence
```

`collect` exits with status **0** when every control passes, **1** when any
control has exceptions (so a scheduler or CI job can tell the two apart) and
**2** for a usage error (missing source, bad catalogue).

To change a policy value, e.g. the dormancy period from 90 to 60 days, copy
`src/itgc_kit/data/controls.yaml`, edit it and pass `--catalogue my.yaml`. No
Python change is needed; the loader validates the file and refuses unknown
checks, duplicate IDs or missing thresholds.

## Sample output

From `itgc-kit collect --demo --out evidence` (seed 42, audit period
2026-01-01 to 2026-12-31):

```
UAR-01   Dormant application accounts             population=3    exceptions=3    EXCEPTION
UAR-02   Privileged application access            population=3    exceptions=2    EXCEPTION
UAR-03   Shared and generic accounts              population=3    exceptions=3    EXCEPTION
HOST-01  Stale Linux accounts                     population=7    exceptions=3    EXCEPTION
HOST-02  UID 0 accounts                           population=2    exceptions=1    EXCEPTION
HOST-03  sudo privileges                          population=5    exceptions=1    EXCEPTION
PWD-01   Application password profile             population=5    exceptions=2    EXCEPTION
PWD-02   Linux password settings (login.defs)     population=4    exceptions=2    EXCEPTION
CHG-01   Changes have an approved ticket          population=30   exceptions=2    EXCEPTION
CHG-02   No self-approved changes                 population=30   exceptions=1    EXCEPTION
SOD-01   Conflicting role combinations            population=18   exceptions=2    EXCEPTION

11 controls, 11 with exceptions. Evidence: evidence/itgc_evidence.xlsx
```

Every control shows exceptions because the synthetic data plants at least one
per control. A few rows from the evidence files:

`PWD-02_host_password_policy.csv`
```
setting,actual,rule,result,finding
PASS_MAX_DAYS,99999,<= 90,FAIL,PASS_MAX_DAYS is 99999; baseline requires <= 90
PASS_MIN_DAYS,0,>= 1,FAIL,PASS_MIN_DAYS is 0; baseline requires >= 1
PASS_MIN_LEN,8,>= 8,PASS,
PASS_WARN_AGE,7,>= 7,PASS,
```

`HOST-02_host_uid0_accounts.csv`
```
account,uid,gecos,shell,finding
root,0,root,/bin/bash,
backdoor,0,Unexplained UID 0,/bin/bash,non-root account with UID 0
```

`SOD-01_sod_conflicts.csv` (exceptions only)
```
username,full_name,account_type,roles,conflicting_pairs,finding
u.devapprv,Planted u.devapprv,named,"CHANGE_APPROVER,DEVELOPER",CHANGE_APPROVER+DEVELOPER,holds 1 conflicting role pair(s)
u.makerchk,Planted u.makerchk,named,"CHECKER,MAKER",CHECKER+MAKER,holds 1 conflicting role pair(s)
```

`control_map.csv` (first rows; the same table is the "Control map" sheet of the XLSX)
```
control_id,area,title,objective,source,evidence_csv,evidence_sheet,population,exceptions,status
UAR-01,User access,Dormant application accounts,Active accounts with no successful login for the dormancy period are identified and disabled.,database,UAR-01_db_dormant_accounts.csv,UAR-01,3,3,EXCEPTION
HOST-02,User access,UID 0 accounts,Only root has UID 0.,host,HOST-02_host_uid0_accounts.csv,HOST-02,2,1,EXCEPTION
```

Workbook sheets: `Control map`, `Run info`, then one sheet per control
(`UAR-01` … `SOD-01`).

## Project layout

```
src/itgc_kit/
  data/controls.yaml   control catalogue: IDs, objectives, thresholds, conflict matrix
  catalogue.py         loads and validates the catalogue
  evidence.py          CheckResult: population + exceptions, PASS/EXCEPTION
  synth.py             seeded synthetic sources: SQLite app DB + Linux host snapshot
  access.py            UAR-01..03: dormant, privileged, generic database accounts
  host.py              parse passwd/shadow/group/sudoers; HOST-01..03
  policy.py            PWD-01..02: password settings vs baseline (>=, <=, ==)
  changes.py           CHG-01..02: change log vs tickets, self-approval
  sod.py               SOD-01: conflicting role pairs
  workbook.py          runs every control, writes CSVs and the XLSX evidence pack
  cli.py               `itgc-kit generate` / `itgc-kit collect`
tests/                 pytest suite, one file per module
docs/ROADMAP.md        build checklist
.github/workflows/ci.yml  tests on Python 3.10 and 3.12, plus a CLI smoke run
```

## Running the tests

```bash
pip install ".[test]"
pytest -v
```

The suite (38 test functions, 40 cases) checks each control against the
planted exceptions in the synthetic data and against small hand-built inputs:
e.g. a never-logged-in account is dormant, a non-root UID 0 is flagged, a
`NOPASSWD: ALL` sudo grant is an exception, a change made and approved by the
same person is caught, MAKER+CHECKER in either order is a conflict, a
catalogue with an unknown check is rejected, password hashes never reach the
evidence, and each CSV matches its workbook sheet. CI runs the suite on every push.

## Why I built it

At Punjab National Bank I have done IT audit across 100+ branches alongside
L2/L3 production support on Oracle and Unix, and much of the audit work was pulling the same evidence by hand each cycle: user lists, password
settings, change records, role conflicts. This kit is my attempt to script
that collection end to end and keep the population, the exceptions and the
control-to-evidence map together, so the evidence is repeatable and traceable
to its source.

## License

MIT, see [LICENSE](LICENSE).
