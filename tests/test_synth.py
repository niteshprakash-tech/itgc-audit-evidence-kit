import sqlite3

from itgc_kit.synth import SynthConfig, generate


def _dump(db):
    con = sqlite3.connect(db)
    try:
        return {t: con.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall()
                for t in ("users", "user_roles", "login_events", "change_log")}
    finally:
        con.close()


def test_same_seed_gives_identical_sources(tmp_path):
    a = generate(tmp_path / "a")
    b = generate(tmp_path / "b")
    assert _dump(a["database"]) == _dump(b["database"])
    for f in ("passwd", "shadow", "group", "login.defs", "sudoers"):
        assert (a["host"] / "etc" / f).read_text() == (b["host"] / "etc" / f).read_text()


def test_different_seed_changes_random_users(tmp_path):
    a = generate(tmp_path / "a", SynthConfig(seed=1))
    b = generate(tmp_path / "b", SynthConfig(seed=2))
    assert _dump(a["database"])["users"] != _dump(b["database"])["users"]


def test_database_contents_are_consistent(tmp_path):
    db = generate(tmp_path)["database"]
    con = sqlite3.connect(db)
    try:
        assert con.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 49
        # last_login matches the newest successful login event for every user
        mismatches = con.execute("""
            SELECT u.username FROM users u
            LEFT JOIN (SELECT user_id, MAX(login_at) m FROM login_events
                       WHERE success = 1 GROUP BY user_id) e ON e.user_id = u.user_id
            WHERE COALESCE(u.last_login, '') <> COALESCE(e.m, '')""").fetchall()
        assert mismatches == []
        # every grant points at a known role, and planted exceptions exist
        assert con.execute("""SELECT COUNT(*) FROM user_roles r
                              LEFT JOIN roles x USING (role_code)
                              WHERE x.role_code IS NULL""").fetchone()[0] == 0
        assert con.execute("SELECT last_login FROM users WHERE username='u.dormant2'").fetchone() == (None,)
        assert con.execute("SELECT COUNT(*) FROM change_log WHERE ticket_id IS NULL").fetchone()[0] == 1
    finally:
        con.close()


def test_host_snapshot_has_expected_shape(tmp_path):
    etc = generate(tmp_path)["host"] / "etc"
    passwd = [l.split(":") for l in (etc / "passwd").read_text().splitlines()]
    shadow = [l.split(":") for l in (etc / "shadow").read_text().splitlines()]
    assert all(len(p) == 7 for p in passwd)
    assert all(len(s) == 9 for s in shadow)
    assert [p[0] for p in passwd] == [s[0] for s in shadow]
    assert "PASS_MAX_DAYS   99999" in (etc / "login.defs").read_text()
    # no real-looking credential material
    assert all(s[1] in ("!!", "$6$synthetic$placeholderhash") for s in shadow)
