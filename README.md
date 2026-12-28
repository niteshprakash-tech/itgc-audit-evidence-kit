# itgc-audit-evidence-kit

> Work in progress — see [docs/ROADMAP.md](docs/ROADMAP.md).

Scripts that gather IT general-controls (ITGC) evidence from an application
database and a Linux host, and package it the way an IT auditor asks for it:

- **User-access review** — dormant, privileged and shared/generic accounts
- **Password policy** — database profile settings and `/etc/login.defs`, compared with a baseline
- **Change log extract** — changes in the audit period, flagged when there is no approved ticket
- **Segregation of duties** — users holding conflicting roles (e.g. maker and checker)

The output is an evidence workbook (CSV files plus one XLSX) with a
control-to-evidence map, so each control in the audit checklist points at the
exact sheet and row count that supports it.

All users, hosts and records are synthetic. No real bank or customer data.
