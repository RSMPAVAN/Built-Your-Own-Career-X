"""`enc doctor` Sheets check: one test row through the real SheetsWriter (MockTransport, no network)."""

from __future__ import annotations

import json

import httpx

from navura_core import doctor

URL = "https://script.google.com/macros/s/FAKE-DEPLOYMENT/exec"
SECRET = "s3cret-value-never-printed"


def _env(monkeypatch, **extra):
    monkeypatch.setattr(doctor, "read_env", lambda: {"SHEETS_LOG_URL": URL, "SHEETS_LOG_SECRET": SECRET, **extra})


def test_sends_one_test_row(monkeypatch, tmp_path):
    _env(monkeypatch)
    got = []

    def handle(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content)
        got.append(body)
        return httpx.Response(200, json={"ok": True, "written": len(body["rows"]),
                                         "last_seq": max(r["seq"] for r in body["rows"])})

    ok, detail = doctor.check_sheets(True, transport=httpx.MockTransport(handle), outbox=tmp_path / "outbox.jsonl")
    assert ok and "confirmed" in detail
    assert len(got) == 1 and got[0]["secret"] == SECRET
    row = got[0]["rows"][0]
    assert row["seq"] == 1 and row["cells"][3] == "doctor.test_row"
    assert (tmp_path / "outbox.jsonl").read_text() == ""  # confirmed rows leave the outbox
    assert SECRET not in detail and URL not in detail


def test_failure_keeps_secrets_out(monkeypatch, tmp_path):
    _env(monkeypatch)

    def handle(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError(f"cannot reach {URL}?secret={SECRET}", request=req)

    ok, detail = doctor.check_sheets(True, transport=httpx.MockTransport(handle), outbox=tmp_path / "o.jsonl")
    assert not ok and "not confirmed" in detail
    assert SECRET not in detail and URL not in detail and "***" in detail
    assert len((tmp_path / "o.jsonl").read_text().splitlines()) == 1  # kept for the mirror to resend


def test_script_error_and_no_row_without_flag(monkeypatch, tmp_path):
    _env(monkeypatch)
    calls = []

    def handle(req: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(200, json={"ok": False, "error": "bad secret"})

    ok, detail = doctor.check_sheets(True, transport=httpx.MockTransport(handle), outbox=tmp_path / "o.jsonl")
    assert not ok and "bad secret" in detail
    calls.clear()
    ok, detail = doctor.check_sheets(False)  # what /health uses: no network
    assert ok and "set" in detail and calls == []


def test_missing_or_disabled(monkeypatch):
    monkeypatch.setattr(doctor, "read_env", lambda: {})
    assert doctor.check_sheets(True)[0] is False
    monkeypatch.setattr(doctor, "read_env", lambda: {"SHEETS_LOG_ENABLED": "false"})
    assert doctor.check_sheets(True) == (True, "disabled (SHEETS_LOG_ENABLED=false)")


def test_run_checks_sends_only_when_asked(monkeypatch):
    seen = []
    monkeypatch.setattr(doctor, "check_sheets", lambda send_test_row=False: (seen.append(send_test_row), (True, "x"))[1])
    monkeypatch.setattr(doctor, "CHECKS", [doctor.Check("Sheets web app", 2, doctor.check_sheets)])
    doctor.run_checks(2)
    doctor.run_checks(2, sheets_test_row=True)
    assert seen == [False, True]
