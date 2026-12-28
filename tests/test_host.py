import pytest

from itgc_kit.catalogue import load_catalogue
from itgc_kit.host import read_accounts, read_sudoers, stale_accounts, sudo_accounts, uid0_accounts
from itgc_kit.synth import generate


@pytest.fixture(scope="module")
def host(tmp_path_factory):
    return generate(tmp_path_factory.mktemp("src"))["host"]


@pytest.fixture(scope="module")
def cat():
    return load_catalogue()


def test_parsers_read_passwd_and_shadow(host):
    accts = {a.name: a for a in read_accounts(host / "etc")}
    assert accts["backdoor"].uid == 0
    assert accts["bin"].interactive is False and accts["bin"].password_set is False
    assert accts["opsuser2"].password_set and accts["opsuser2"].last_change.isoformat() == "2026-04-25"


def test_stale_accounts_skip_system_and_locked(host, cat):
    res = stale_accounts(host, cat)
    names = {r["account"] for r in res.rows}
    assert "sshd" not in names and "bin" not in names      # nologin, locked
    assert {r["account"] for r in res.exceptions} == {"root", "opsuser2", "shared_ops"}


def test_uid0_only_root_allowed(host, cat):
    res = uid0_accounts(host, cat)
    assert [r["account"] for r in res.rows] == ["root", "backdoor"]
    assert [r["account"] for r in res.exceptions] == ["backdoor"]


def test_sudo_expands_groups_and_flags_nopasswd_all(host, cat):
    res = sudo_accounts(host, cat)
    via_wheel = sorted(r["account"] for r in res.rows if r["granted_via"] == "%wheel")
    assert via_wheel == ["appadm", "opsuser1"]
    # a NOPASSWD rule restricted to one command is fine; NOPASSWD: ALL is not
    oracle = next(r for r in res.rows if r["account"] == "oracle")
    assert oracle["nopasswd"] == "Y" and oracle["finding"] == ""
    assert [r["account"] for r in res.exceptions] == ["shared_ops"]


def test_sudoers_parser_handles_unknown_user_and_comments(tmp_path, cat):
    host = generate(tmp_path)["host"]
    sudoers = host / "etc" / "sudoers"
    sudoers.write_text(sudoers.read_text()
                       + "# a comment\nCmnd_Alias SVC = /bin/systemctl\nghost ALL=(ALL) ALL\n")
    assert [r.principal for r in read_sudoers(host / "etc")][-1] == "ghost"
    res = sudo_accounts(host, cat)
    ghost = next(r for r in res.rows if r["account"] == "ghost")
    assert ghost["finding"] == "account not in /etc/passwd"


def test_no_password_hashes_in_evidence(host, cat):
    for res in (stale_accounts(host, cat), uid0_accounts(host, cat), sudo_accounts(host, cat)):
        for row in res.rows:
            assert not any("$6$" in str(v) for v in row.values())
