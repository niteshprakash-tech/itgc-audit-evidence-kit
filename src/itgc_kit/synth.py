"""Generate synthetic evidence sources: a SQLite application database and a
Linux host snapshot (the handful of /etc files an auditor asks for).

Everything is produced from a seed, so the same seed always gives the same
users, logins and changes. Bulk records are random; a small set of known
exceptions is planted on purpose so the checks always have something to find
and the tests can assert on exact names.

No real people, banks or hosts: names come from a short invented list.
"""

from __future__ import annotations

import random
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

FIRST = ["Aarav", "Diya", "Kabir", "Meera", "Rohan", "Isha", "Vikram", "Ananya",
         "Arjun", "Kavya", "Nikhil", "Pooja", "Sameer", "Tara", "Yash", "Neha"]
LAST = ["Sharma", "Verma", "Iyer", "Nair", "Gupta", "Rao", "Mehta", "Das",
        "Bose", "Kulkarni", "Joshi", "Reddy"]

ROLES = [
    # role_code, description, privileged
    ("TELLER", "Cash and transfer entry", 0),
    ("MAKER", "Create payment / master-data records", 0),
    ("CHECKER", "Authorise records created by a maker", 0),
    ("BRANCH_MGR", "Branch-level approvals", 0),
    ("REPORT_VIEW", "Read-only MIS reports", 0),
    ("USER_ADMIN", "Create users and grant roles", 1),
    ("DBA", "Database administration", 1),
    ("SYS_ADMIN", "Application configuration", 1),
    ("DEVELOPER", "Deploy and change application code", 0),
    ("CHANGE_APPROVER", "Approve production changes", 0),
]

SCHEMA = """
CREATE TABLE users (
    user_id      INTEGER PRIMARY KEY,
    username     TEXT NOT NULL UNIQUE,
    full_name    TEXT,
    account_type TEXT NOT NULL CHECK (account_type IN ('named','generic','service')),
    status       TEXT NOT NULL CHECK (status IN ('ACTIVE','LOCKED','DISABLED')),
    created_on   TEXT NOT NULL,
    last_login   TEXT
);
CREATE TABLE roles (
    role_code   TEXT PRIMARY KEY,
    description TEXT NOT NULL,
    privileged  INTEGER NOT NULL CHECK (privileged IN (0,1))
);
CREATE TABLE user_roles (
    user_id    INTEGER NOT NULL REFERENCES users(user_id),
    role_code  TEXT NOT NULL REFERENCES roles(role_code),
    granted_on TEXT NOT NULL,
    granted_by TEXT NOT NULL,
    PRIMARY KEY (user_id, role_code)
);
CREATE TABLE login_events (
    event_id INTEGER PRIMARY KEY,
    user_id  INTEGER NOT NULL REFERENCES users(user_id),
    login_at TEXT NOT NULL,
    success  INTEGER NOT NULL CHECK (success IN (0,1))
);
CREATE TABLE password_profile (
    setting TEXT PRIMARY KEY,
    value   TEXT NOT NULL
);
CREATE TABLE change_log (
    change_id     TEXT PRIMARY KEY,
    object_name   TEXT NOT NULL,
    change_type   TEXT NOT NULL,
    changed_by    TEXT NOT NULL,
    changed_at    TEXT NOT NULL,
    ticket_id     TEXT,
    ticket_status TEXT,
    approved_by   TEXT
);
"""

# Database password profile. Two settings are deliberately weaker than the
# baseline in the control catalogue (min length 6, no lockout after 10).
PASSWORD_PROFILE = {
    "min_length": "6",
    "max_age_days": "90",
    "history_count": "5",
    "lockout_attempts": "10",
    "complexity_required": "Y",
}

# Planted exceptions: (username, account_type, status, roles, days since last login or None)
PLANTED_USERS = [
    ("admin", "generic", "ACTIVE", ["SYS_ADMIN", "USER_ADMIN"], 3),
    ("batchuser", "service", "ACTIVE", ["DBA"], 0),
    ("testuser1", "generic", "ACTIVE", ["MAKER"], 200),
    ("u.dormant1", "named", "ACTIVE", ["TELLER"], 120),
    ("u.dormant2", "named", "ACTIVE", ["REPORT_VIEW"], None),  # never logged in
    ("u.makerchk", "named", "ACTIVE", ["MAKER", "CHECKER"], 2),
    ("u.devapprv", "named", "ACTIVE", ["DEVELOPER", "CHANGE_APPROVER"], 5),
    ("u.dba1", "named", "ACTIVE", ["DBA"], 1),
    ("u.leaver", "named", "DISABLED", ["TELLER"], 300),  # disabled: not dormant-flagged
]


@dataclass(frozen=True)
class SynthConfig:
    seed: int = 42
    as_of: date = date(2026, 12, 31)
    random_users: int = 40
    changes: int = 30


def _ts(d: datetime) -> str:
    return d.strftime("%Y-%m-%d %H:%M:%S")


def build_database(path: Path, cfg: SynthConfig = SynthConfig()) -> Path:
    """Create the synthetic application database at ``path``."""
    rng = random.Random(cfg.seed)
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    as_of = datetime.combine(cfg.as_of, datetime.min.time()).replace(hour=18)

    con = sqlite3.connect(path)
    try:
        con.executescript(SCHEMA)
        con.executemany("INSERT INTO roles VALUES (?,?,?)", ROLES)
        con.executemany("INSERT INTO password_profile VALUES (?,?)",
                        sorted(PASSWORD_PROFILE.items()))

        users: list[tuple] = []
        grants: list[tuple] = []
        uid = 0
        for username, acct, status, roles, days in PLANTED_USERS:
            uid += 1
            last = None if days is None else _ts(as_of - timedelta(days=days, hours=2))
            full = None if acct != "named" else f"Planted {username}"
            users.append((uid, username, full, acct, status, "2020-04-01", last))
            for r in roles:
                grants.append((uid, r, "2021-01-15", "u.useradm"))

        # Random named users: one or two ordinary roles, recent logins.
        ordinary = ["TELLER", "MAKER", "CHECKER", "BRANCH_MGR", "REPORT_VIEW"]
        seen = {u[1] for u in users}
        while uid < len(PLANTED_USERS) + cfg.random_users:
            first, last_name = rng.choice(FIRST), rng.choice(LAST)
            username = f"{first[0].lower()}.{last_name.lower()}{rng.randint(1, 99)}"
            if username in seen:
                continue
            seen.add(username)
            uid += 1
            created = cfg.as_of - timedelta(days=rng.randint(100, 2000))
            last_login = _ts(as_of - timedelta(days=rng.randint(0, 60), minutes=rng.randint(0, 600)))
            users.append((uid, username, f"{first} {last_name}", "named", "ACTIVE",
                          created.isoformat(), last_login))
            # Never MAKER+CHECKER together for random users: SoD exceptions are planted only.
            first_role = rng.choice(ordinary)
            grants.append((uid, first_role, created.isoformat(), "u.useradm"))
            if rng.random() < 0.3 and first_role not in ("MAKER", "CHECKER"):
                grants.append((uid, "REPORT_VIEW" if first_role != "REPORT_VIEW" else "TELLER",
                               created.isoformat(), "u.useradm"))

        con.executemany("INSERT INTO users VALUES (?,?,?,?,?,?,?)", users)
        con.executemany("INSERT INTO user_roles VALUES (?,?,?,?)", grants)

        # Login events consistent with users.last_login (plus some failures).
        events = []
        eid = 0
        for u in users:
            if u[6] is None:
                continue
            last_dt = datetime.strptime(u[6], "%Y-%m-%d %H:%M:%S")
            for k in range(rng.randint(1, 4), 0, -1):
                eid += 1
                events.append((eid, u[0], _ts(last_dt - timedelta(days=7 * k)), 1))
            if rng.random() < 0.2:
                eid += 1
                events.append((eid, u[0], _ts(last_dt - timedelta(minutes=5)), 0))
            eid += 1
            events.append((eid, u[0], u[6], 1))
        con.executemany("INSERT INTO login_events VALUES (?,?,?,?)", events)

        con.executemany("INSERT INTO change_log VALUES (?,?,?,?,?,?,?,?)",
                        _changes(rng, cfg))
        con.commit()
    finally:
        con.close()
    return path


def _changes(rng: random.Random, cfg: SynthConfig) -> list[tuple]:
    objects = ["PKG_NEFT_BATCH", "PKG_INTEREST", "TBL_ACCOUNTS", "VW_DAILY_MIS",
               "JOB_EOD_RUN", "PARAM_LIMITS", "PKG_GL_POSTING"]
    devs = ["u.dev1", "u.dev2", "u.dev3"]
    approvers = ["u.cab1", "u.cab2"]
    rows = []
    # Audit period is the calendar year of as_of; a few changes fall before it.
    start = date(cfg.as_of.year, 1, 1) - timedelta(days=20)
    for i in range(1, cfg.changes + 1):
        when = datetime.combine(start + timedelta(days=rng.randint(0, 380)),
                                datetime.min.time()) + timedelta(hours=rng.randint(9, 22))
        when = min(when, datetime.combine(cfg.as_of, datetime.min.time()))
        rows.append((f"CHG{i:04d}", rng.choice(objects),
                     rng.choice(["DEPLOY", "ALTER", "CONFIG"]), rng.choice(devs),
                     _ts(when), f"CR-{5000 + i}", "APPROVED", rng.choice(approvers)))
    # Planted exceptions inside the audit period.
    y = cfg.as_of.year
    rows += [
        ("CHG9001", "PKG_GL_POSTING", "DEPLOY", "u.dev2", f"{y}-03-14 21:40:00", None, None, None),
        ("CHG9002", "PARAM_LIMITS", "CONFIG", "u.dev1", f"{y}-06-02 11:05:00", "CR-9002", "PENDING", None),
        ("CHG9003", "JOB_EOD_RUN", "ALTER", "u.devapprv", f"{y}-09-19 19:30:00", "CR-9003", "APPROVED", "u.devapprv"),
    ]
    return rows


# --- Linux host snapshot -------------------------------------------------

LOGIN_DEFS = """\
# Synthetic /etc/login.defs snapshot (only the settings the audit reads)
MAIL_DIR        /var/spool/mail
PASS_MAX_DAYS   99999
PASS_MIN_DAYS   0
PASS_MIN_LEN    8
PASS_WARN_AGE   7
UID_MIN         1000
UID_MAX         60000
ENCRYPT_METHOD  SHA512
"""

# (name, uid, gid, gecos, home, shell, days since last password change or None for locked)
HOST_ACCOUNTS = [
    ("root", 0, 0, "root", "/root", "/bin/bash", 400),
    ("bin", 1, 1, "bin", "/bin", "/sbin/nologin", None),
    ("daemon", 2, 2, "daemon", "/sbin", "/sbin/nologin", None),
    ("sshd", 74, 74, "Privilege-separated SSH", "/var/empty/sshd", "/sbin/nologin", None),
    ("oracle", 1001, 1001, "Oracle software owner", "/home/oracle", "/bin/bash", 30),
    ("appadm", 1002, 1002, "Application admin", "/home/appadm", "/bin/bash", 45),
    ("opsuser1", 1003, 1003, "Ops user one", "/home/opsuser1", "/bin/bash", 20),
    ("opsuser2", 1004, 1003, "Ops user two", "/home/opsuser2", "/bin/bash", 250),
    ("backdoor", 0, 0, "Unexplained UID 0", "/home/backdoor", "/bin/bash", 10),
    ("shared_ops", 1005, 1003, "Shared ops login", "/home/shared_ops", "/bin/bash", 600),
]

HOST_GROUPS = [("root", 0, []), ("bin", 1, []), ("daemon", 2, []), ("sshd", 74, []),
               ("oinstall", 1001, ["oracle"]), ("appadm", 1002, []),
               ("ops", 1003, ["opsuser1", "opsuser2", "shared_ops"]),
               ("wheel", 10, ["appadm", "opsuser1"])]

SUDOERS = """\
# Synthetic /etc/sudoers snapshot
Defaults    requiretty
root        ALL=(ALL)       ALL
%wheel      ALL=(ALL)       ALL
oracle      ALL=(root)      NOPASSWD: /usr/bin/systemctl restart oracle-ohasd
shared_ops  ALL=(ALL)       NOPASSWD: ALL
"""


def build_host_snapshot(root: Path, cfg: SynthConfig = SynthConfig()) -> Path:
    """Write etc/passwd, shadow, group, login.defs and sudoers under ``root``."""
    etc = Path(root) / "etc"
    etc.mkdir(parents=True, exist_ok=True)
    epoch_days = (cfg.as_of - date(1970, 1, 1)).days
    passwd, shadow = [], []
    for name, uid, gid, gecos, home, shell, age in HOST_ACCOUNTS:
        passwd.append(f"{name}:x:{uid}:{gid}:{gecos}:{home}:{shell}")
        if age is None:
            shadow.append(f"{name}:!!:{epoch_days - 3000}:0:99999:7:::")
        else:
            # Hash is a fixed placeholder: no real credential material.
            shadow.append(f"{name}:$6$synthetic$placeholderhash:{epoch_days - age}:0:99999:7:::")
    group = [f"{g}:x:{gid}:{','.join(m)}" for g, gid, m in HOST_GROUPS]
    (etc / "passwd").write_text("\n".join(passwd) + "\n")
    (etc / "shadow").write_text("\n".join(shadow) + "\n")
    (etc / "group").write_text("\n".join(group) + "\n")
    (etc / "login.defs").write_text(LOGIN_DEFS)
    (etc / "sudoers").write_text(SUDOERS)
    return Path(root)


def generate(out_dir: Path, cfg: SynthConfig = SynthConfig()) -> dict[str, Path]:
    """Build both sources under ``out_dir`` and return their paths."""
    out_dir = Path(out_dir)
    db = build_database(out_dir / "app.db", cfg)
    host = build_host_snapshot(out_dir / "host", cfg)
    return {"database": db, "host": host}
