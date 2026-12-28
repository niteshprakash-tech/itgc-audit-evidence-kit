# Roadmap

Target completion: 2026-12-31

- [ ] Synthetic sources: SQLite application database (users, roles, logins, password profile, change log) and a Linux host snapshot (passwd, shadow, group, login.defs, sudoers), generated from a seed
- [ ] Control catalogue (YAML) with control IDs, objectives and thresholds; loader with validation
- [ ] User-access review: dormant, privileged and shared/generic accounts from the database (with tests)
- [ ] Linux host collector: parse passwd/shadow/group/sudoers; dormant, UID 0 and sudo accounts (with tests)
- [ ] Password-policy check: database profile and login.defs against the baseline, pass/fail per setting (with tests)
- [ ] Change-log extract for the audit period; changes without an approved ticket or made by the approver (with tests)
- [ ] Segregation-of-duties conflicts from a conflict matrix (with tests)
- [ ] GitHub Actions CI running pytest
- [ ] Evidence workbook writer: CSV per test, XLSX with a control-to-evidence map sheet; `itgc-kit collect` CLI
- [ ] README: summary, quick start, sample output, layout, tests, why I built it
