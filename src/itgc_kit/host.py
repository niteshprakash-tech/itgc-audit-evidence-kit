"""Linux host collector (controls HOST-01..03).

Reads a copy of the /etc files an auditor asks for (passwd, shadow, group,
sudoers) from a directory, so the same code runs against a live host
(``--host-root /``) or a snapshot collected earlier. Nothing is written to the
host, and password hashes are never copied into the evidence: only whether a
password is set and when it last changed.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from .catalogue import Catalogue
from .evidence import CheckResult

NON_INTERACTIVE_SHELLS = {"/sbin/nologin", "/usr/sbin/nologin", "/bin/false", "/usr/bin/false"}
EPOCH = date(1970, 1, 1)


@dataclass(frozen=True)
class Account:
    name: str
    uid: int
    gid: int
    gecos: str
    home: str
    shell: str
    password_set: bool          # from shadow: False when locked (!, !!, *) or empty
    last_change: date | None    # from shadow field 3 (days since 1970-01-01)

    @property
    def interactive(self) -> bool:
        return self.shell not in NON_INTERACTIVE_SHELLS


@dataclass(frozen=True)
class SudoRule:
    principal: str      # user name or %group as written
    runas: str
    commands: str
    nopasswd: bool
    line_no: int


def _lines(path: Path) -> list[str]:
    return [l for l in path.read_text().splitlines() if l.strip() and not l.lstrip().startswith("#")]


def read_accounts(etc: Path) -> list[Account]:
    shadow = {}
    for line in _lines(etc / "shadow"):
        f = line.split(":")
        shadow[f[0]] = f
    out = []
    for line in _lines(etc / "passwd"):
        name, _, uid, gid, gecos, home, shell = line.split(":")
        s = shadow.get(name)
        pw_set = bool(s) and bool(s[1]) and not s[1].startswith(("!", "*"))
        last = EPOCH + timedelta(days=int(s[2])) if s and s[2].isdigit() else None
        out.append(Account(name, int(uid), int(gid), gecos, home, shell, pw_set, last))
    return out


def read_groups(etc: Path) -> dict[str, tuple[int, list[str]]]:
    groups = {}
    for line in _lines(etc / "group"):
        name, _, gid, members = line.split(":")
        groups[name] = (int(gid), [m for m in members.split(",") if m])
    return groups


def read_sudoers(etc: Path) -> list[SudoRule]:
    """Parse the common one-line form ``who host=(runas) [NOPASSWD:] commands``.
    Defaults lines and aliases are skipped; this is evidence gathering, not a
    full sudoers grammar."""
    rules = []
    for n, raw in enumerate((etc / "sudoers").read_text().splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith("#") or line.startswith("Defaults") \
                or line.split()[0].endswith("_Alias") or "=" not in line:
            continue
        who, rest = line.split(None, 1)
        _, spec = rest.split("=", 1)
        spec = spec.strip()
        runas = "root"
        if spec.startswith("("):
            runas, spec = spec[1:].split(")", 1)
            spec = spec.strip()
        nopasswd = spec.startswith("NOPASSWD:")
        if nopasswd:
            spec = spec[len("NOPASSWD:"):].strip()
        rules.append(SudoRule(who, runas, spec, nopasswd, n))
    return rules


def _etc(host_root: Path | str) -> Path:
    return Path(host_root) / "etc"


def stale_accounts(host_root: Path | str, cat: Catalogue) -> CheckResult:
    """HOST-01: interactive accounts with a password that has not been changed
    within ``stale_days`` of the period end. Shadow has no last-login field, so
    password age is the evidence used here; lastlog/wtmp would be a follow-up."""
    control = cat.by_check("host_stale_accounts")
    limit = control.thresholds["stale_days"]
    as_of = cat.period_end
    res = CheckResult(control.id, control.check, control.title,
                      ["account", "uid", "shell", "password_last_changed",
                       "days_since_change", "finding"])
    for a in read_accounts(_etc(host_root)):
        if not (a.interactive and a.password_set):
            continue
        days = (as_of - a.last_change).days if a.last_change else None
        finding = ""
        if days is None:
            finding = "password set but no last-change date"
        elif days >= limit:
            finding = f"password not changed for {days} days (limit {limit})"
        res.rows.append({"account": a.name, "uid": a.uid, "shell": a.shell,
                         "password_last_changed": a.last_change.isoformat() if a.last_change else "",
                         "days_since_change": "" if days is None else days,
                         "finding": finding})
    return res


def uid0_accounts(host_root: Path | str, cat: Catalogue) -> CheckResult:
    """HOST-02: every account with UID 0; anything other than root is an exception."""
    control = cat.by_check("host_uid0_accounts")
    res = CheckResult(control.id, control.check, control.title,
                      ["account", "uid", "gecos", "shell", "finding"])
    for a in read_accounts(_etc(host_root)):
        if a.uid == 0:
            res.rows.append({"account": a.name, "uid": 0, "gecos": a.gecos, "shell": a.shell,
                             "finding": "" if a.name == "root" else "non-root account with UID 0"})
    return res


def sudo_accounts(host_root: Path | str, cat: Catalogue) -> CheckResult:
    """HOST-03: who can run what through sudo, with %group rules expanded to
    their members. Exceptions: NOPASSWD on ALL commands, and rules naming an
    account that does not exist."""
    control = cat.by_check("host_sudo_accounts")
    etc = _etc(host_root)
    accounts = {a.name: a for a in read_accounts(etc)}
    groups = read_groups(etc)
    res = CheckResult(control.id, control.check, control.title,
                      ["account", "granted_via", "runas", "commands", "nopasswd",
                       "sudoers_line", "finding"])
    for rule in read_sudoers(etc):
        if rule.principal.startswith("%"):
            gname = rule.principal[1:]
            gid, members = groups.get(gname, (None, []))
            primary = [a.name for a in accounts.values() if gid is not None and a.gid == gid]
            names = sorted(set(members) | set(primary))
        else:
            names = [rule.principal]
        for name in names:
            problems = []
            if name not in accounts:
                problems.append("account not in /etc/passwd")
            if rule.nopasswd and rule.commands.strip() == "ALL":
                problems.append("NOPASSWD on ALL commands")
            res.rows.append({"account": name, "granted_via": rule.principal,
                             "runas": rule.runas, "commands": rule.commands,
                             "nopasswd": "Y" if rule.nopasswd else "N",
                             "sudoers_line": rule.line_no, "finding": "; ".join(problems)})
    return res


def run_host_review(host_root: Path | str, cat: Catalogue) -> list[CheckResult]:
    return [stale_accounts(host_root, cat), uid0_accounts(host_root, cat),
            sudo_accounts(host_root, cat)]
