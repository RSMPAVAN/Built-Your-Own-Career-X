"""`enc --help`, `enc doctor` and the .env writer."""

from typer.testing import CliRunner

from navura_core import doctor
from navura_core.cli import app
from navura_core.envfile import read_env, set_env_value

runner = CliRunner()


def test_help_lists_commands():
    r = runner.invoke(app, ["--help"])
    assert r.exit_code == 0
    for cmd in ["doctor", "claude", "events", "graph", "gpu", "web", "gate"]:
        assert cmd in r.output


def test_no_login_command():
    # Owner decision 2026-12-12: the website has no login (spec §14.5).
    r = runner.invoke(app, ["auth", "--help"])
    assert r.exit_code != 0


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


def test_set_env_value_keeps_other_lines(tmp_path):
    # Used in M5 to write NITHYA_VOICE_ID after gate G5.
    p = tmp_path / ".env"
    p.write_text("A=1\nNITHYA_VOICE_ID=  # filled at gate G5\nB=\"two words\"\n")
    set_env_value("NITHYA_VOICE_ID", "v123", p)
    set_env_value("NEW", "x", p)
    env = read_env(p)
    assert env == {"A": "1", "NITHYA_VOICE_ID": "v123", "B": "two words", "NEW": "x"}
    assert "# filled at gate G5" in p.read_text()
    assert oct(p.stat().st_mode & 0o777) == "0o600"
