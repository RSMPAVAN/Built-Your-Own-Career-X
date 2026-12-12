"""`enc --help`, `enc doctor`, auth helpers and the .env writer."""

from typer.testing import CliRunner

from navura_core import auth, doctor
from navura_core.cli import app
from navura_core.envfile import read_env, set_env_value

runner = CliRunner()


def test_help_lists_commands():
    r = runner.invoke(app, ["--help"])
    assert r.exit_code == 0
    for cmd in ["doctor", "auth", "claude", "events", "graph", "gpu", "web", "gate"]:
        assert cmd in r.output


def test_doctor_runs_offline():
    r = runner.invoke(app, ["doctor", "--offline"])
    assert r.exit_code in (0, 1)  # 1 = some red line, still a clean run
    assert "Python 3.11" in r.output and "target M1" in r.output


def test_red_vs_amber_by_milestone(monkeypatch):
    fail = doctor.Check("x", 5, lambda: (False, "nope"))
    monkeypatch.setattr(doctor, "CHECKS", [fail])
    assert doctor.run_checks(1)[0].status == doctor.AMBER
    assert doctor.run_checks(5)[0].status == doctor.RED


def test_broken_check_does_not_crash(monkeypatch):
    def boom():
        raise RuntimeError("secret-value")
    monkeypatch.setattr(doctor, "CHECKS", [doctor.Check("x", 0, boom)])
    res = doctor.run_checks(1)[0]
    assert res.status == doctor.RED and "secret-value" not in res.detail


def test_password_hash_roundtrip():
    h = auth.hash_password("correct horse")
    assert auth.verify_password("correct horse", h)
    assert not auth.verify_password("wrong", h)


def test_set_env_value_keeps_other_lines(tmp_path):
    p = tmp_path / ".env"
    p.write_text("A=1\nENC_SESSION_SECRET=  # enc auth new-secret\nB=\"two words\"\n")
    set_env_value("ENC_SESSION_SECRET", "s3", p)
    set_env_value("NEW", "x", p)
    env = read_env(p)
    assert env == {"A": "1", "ENC_SESSION_SECRET": "s3", "B": "two words", "NEW": "x"}
    assert "# enc auth new-secret" in p.read_text()
    assert oct(p.stat().st_mode & 0o777) == "0o600"


def test_login_keys_reject_plain_password(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("ENC_USER=owner\nENC_PASSWORD_HASH=hunter2\nENC_SESSION_SECRET=" + "x" * 64 + "\n")
    monkeypatch.setattr(doctor, "read_env", lambda: read_env(env))
    ok, detail = doctor.check_login_keys()
    assert not ok and "bcrypt" in detail and "hunter2" not in detail
    set_env_value("ENC_PASSWORD_HASH", auth.hash_password("pw"), env)
    assert doctor.check_login_keys()[0]
