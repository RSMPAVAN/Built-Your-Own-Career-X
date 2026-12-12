"""§9 gate protocol, without the graph."""

import json

import pytest

from navura_core.claude_queue import ClaudeQueue
from navura_core.contract import GateDecide, GateOption, GatePick
from navura_core.db import connect
from navura_core.events import EventLog
from navura_core.gates import GateError, GateStore

E = "20261212-gate-test"
OPTS = [GateOption(option_id="A", summary="first"), GateOption(option_id="B", summary="second")]


@pytest.fixture
def store(tmp_path):
    conn = connect(tmp_path / "g.db")
    log = EventLog(conn)
    return GateStore(conn, log, tmp_path, decisions_path=tmp_path / "DECISIONS.md", queue=ClaudeQueue(conn, log))


def ready(store, gate="g3_script", claude="A"):
    store.write_options(E, gate, OPTS)
    store.write_claude_pick(E, gate, claude, "hook is stronger")
    return store.open(E, gate)


def types(store):
    return [e.type for e in reversed(store.log.list(limit=1000))]


def test_refuses_to_ask_without_claude_json(store):
    store.write_options(E, "g3_script", OPTS)
    with pytest.raises(GateError) as e:
        store.open(E, "g3_script")
    assert e.value.code == "claude_pick_missing"
    with pytest.raises(GateError):
        store.pick(E, "g3_script", GatePick(option_id="A"))  # never opened -> cannot be asked
    assert "gate.opened" not in types(store)


def test_claude_json_written_first_and_validated(store, tmp_path):
    store.write_options(E, "g3_script", OPTS)
    with pytest.raises(GateError):
        store.write_claude_pick(E, "g3_script", "Z", "not an option")
    store.write_claude_pick(E, "g3_script", "A", "reason")
    data = json.loads((tmp_path / "episodes" / E / "gates" / "g3_script.claude.json").read_text())
    assert data["option_id"] == "A" and data["reason"] == "reason" and data["written_at"]
    store.open(E, "g3_script")
    store.pick(E, "g3_script", GatePick(option_id="B"))
    with pytest.raises(GateError) as e:  # cannot change Claude's pick after the user picked
        store.write_claude_pick(E, "g3_script", "B", "copying the user")
    assert e.value.code == "too_late"


def test_options_must_be_two_or_three(store):
    with pytest.raises(GateError):
        store.write_options(E, "g2_slices", OPTS[:1])


def test_blind_pick_then_reveal(store):
    g = ready(store)
    assert g.status == "open" and g.claude_pick is None and g.claude_reason is None and g.agreed is None
    assert [x.claude_pick for x in store.list("open")] == [None]
    g = store.pick(E, "g3_script", GatePick(option_id="A"))
    assert g.claude_pick == "A" and g.claude_reason == "hook is stronger" and g.agreed is True
    assert g.status == "picked"
    assert types(store)[-2:] == ["gate.user_picked", "gate.claude_revealed"]
    with pytest.raises(GateError):
        store.pick(E, "g3_script", GatePick(option_id="B"))  # blind pick happens once


def test_agreed_decision_writes_files_and_one_line(store, tmp_path):
    ready(store, "g2_slices")
    store.pick(E, "g2_slices", GatePick(option_id="A"))
    g = store.decide(E, "g2_slices", GateDecide(final="A"))
    assert g.status == "decided" and g.final == "A"
    d = json.loads((tmp_path / "episodes" / E / "gates" / "g2_slices.decision.json").read_text())
    assert d["user_pick"] == "A" and d["claude_pick"] == "A" and d["agreed"] is True and d["final"] == "A"
    assert d["rounds"] == [] and d["decided_at"]
    lines = (tmp_path / "DECISIONS.md").read_text().splitlines()
    assert len(lines) == 1
    assert f" {E} G2 user=A claude=A final=A agreed=true reason=" in lines[0]
    assert (tmp_path / "episodes" / E / "gates" / "gate_log.md").read_text().splitlines() == lines
    assert store.list("open") == []
    with pytest.raises(GateError):
        store.decide(E, "g2_slices", GateDecide(final="B"))


def test_why_rounds_max_two_and_user_wins(store, tmp_path):
    ready(store, "g3_script", claude="A")
    g = store.pick(E, "g3_script", GatePick(option_id="B"))
    assert g.status == "debating" and g.agreed is False
    with pytest.raises(GateError):
        store.why(E, "g3_script", "   ")
    store.why(E, "g3_script", "B has the better hook")
    t1 = store.queue.by_key(f"{E}/g3_script/a1/why1")
    assert t1.kind == "gate_reply" and t1.input["user_pick"] == "B" and t1.input["claude_pick"] == "A"
    with pytest.raises(GateError) as e:
        store.why(E, "g3_script", "again before a reply")
    assert e.value.code == "reply_pending"
    store.add_reply(E, "g3_script", "A cites fact f2")
    store.why(E, "g3_script", "still B")
    store.add_reply(E, "g3_script", "fair, but A")
    with pytest.raises(GateError) as e:
        store.why(E, "g3_script", "third round")
    assert e.value.code == "max_rounds"
    g = store.decide(E, "g3_script", GateDecide(final="B"))  # still split -> user's final wins
    assert g.final == "B" and [r.who for r in g.rounds] == ["user", "claude", "user", "claude"]
    line = (tmp_path / "DECISIONS.md").read_text().strip()
    assert "G3 user=B claude=A final=B agreed=false" in line and 'reason="still B"' in line
    ev = types(store)
    assert ev.count("gate.why") == 2 and ev.count("gate.reply") == 2 and ev[-1] == "gate.decided"


def test_why_only_after_disagreement(store):
    ready(store)
    store.pick(E, "g3_script", GatePick(option_id="A"))
    with pytest.raises(GateError) as e:
        store.why(E, "g3_script", "no need")
    assert e.value.code == "not_debating"


@pytest.mark.parametrize("gate", ["g1_brief", "g2_slices", "g6_mood_props_outfit", "g7_shot_list"])
def test_quick_accept_allowed(store, gate, tmp_path):
    ready(store, gate, claude="B")
    g = store.pick(E, gate, GatePick(quick_accept=True))
    assert g.user_pick == "B" and g.quick_accept and g.agreed and g.claude_pick == "B"
    store.decide(E, gate, GateDecide(final="B"))
    assert "quick_accept=true" in (tmp_path / "DECISIONS.md").read_text()


@pytest.mark.parametrize("gate", ["g3_script", "g4_guest_image", "g5_guest_voice", "g8_shot_picks",
                                  "g9_rough_cut", "g10_shorts_thumbs", "release"])
def test_quick_accept_refused(store, gate):
    ready(store, gate)
    with pytest.raises(GateError) as e:
        store.pick(E, gate, GatePick(quick_accept=True))
    assert e.value.code == "quick_accept_not_allowed"
    assert store.get(E, gate).claude_pick is None  # still blind


def test_decide_requires_pick_and_redo_needs_note(store):
    ready(store)
    with pytest.raises(GateError) as e:
        store.decide(E, "g3_script", GateDecide(final="A"))
    assert e.value.code == "not_picked"
    store.pick(E, "g3_script", GatePick(option_id="A"))
    with pytest.raises(GateError):
        store.decide(E, "g3_script", GateDecide(final="redo"))
    g = store.decide(E, "g3_script", GateDecide(final="redo", note="cold open is weak"))
    assert g.final == "redo"


def test_new_attempt_needs_new_claude_pick(store):
    ready(store, "g2_slices")
    store.pick(E, "g2_slices", GatePick(option_id="A"))
    store.decide(E, "g2_slices", GateDecide(final="redo", note="more conflict"))
    with pytest.raises(GateError):
        store.open(E, "g2_slices", attempt=2)  # the attempt-1 claude.json does not count
    store.write_claude_pick(E, "g2_slices", "B", "new pick", attempt=2)
    g = store.open(E, "g2_slices", attempt=2)
    assert g.status == "open" and g.user_pick is None and g.claude_pick is None


def test_unknown_gate(store):
    with pytest.raises(GateError):
        store.write_options(E, "g99", OPTS)
