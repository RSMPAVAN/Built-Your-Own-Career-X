"""§7 schemas and §18.2 Script QA checks."""

import pytest
from pydantic import ValidationError

from navura_core.contract import Brief, BriefField
from verticals.encounter import checks
from verticals.encounter import schemas as s


def shot(**kw):
    base = dict(id="sh1", start=0, end=8, type="talking", angle="A3", speaker="anchor", line_id="l1",
                source_frame="frames/sh1.png", duration=8)
    return s.Shot(**{**base, **kw})


def test_talking_shot_max_ten_seconds():
    assert shot(end=10, duration=10).duration == 10
    with pytest.raises(ValidationError, match="C6"):
        shot(end=10.5, duration=10.5)
    assert shot(type="broll", speaker=None, line_id=None, end=12, duration=12).duration == 12
    with pytest.raises(ValidationError):
        shot(end=5, duration=8)  # duration must equal end - start
    with pytest.raises(ValidationError):
        shot(line_id=None)
    sh = shot()
    assert sh.jl_offset == 0.0 and sh.clip is None
    assert shot(jl_offset=-0.4, clip="episodes/e/clips/sh1.mp4").jl_offset == -0.4


def line(**kw):
    return s.ScriptLine(**{**dict(id="l1", segment="cold_open", speaker="anchor", text="Hi", camera="A3",
                                  est_seconds=5), **kw})


def test_script_line_rules():
    with pytest.raises(ValidationError):
        line(factual=True)  # factual claim without fact_ids
    with pytest.raises(ValidationError):
        line(camera="broll")
    with pytest.raises(ValidationError):
        line(segment="slice_6")
    assert line(factual=True, fact_ids=["f1"]).fact_ids == ["f1"]


def test_factsheet_and_slices():
    with pytest.raises(ValidationError):
        s.Fact(id="f1", claim="x", source_url="wikipedia")
    sc = {"surprise": 3, "emotion": 3, "conflict": 3, "occasion_fit": 3, "visual_potential": 3}
    cands = [{"id": f"s{i}", "title": "t", "summary": "x", "scores": sc} for i in range(10)]
    s.Slices(candidates=cands, chosen=["s0", "s1", "s2", "s3", "s4"])
    with pytest.raises(ValidationError):
        s.Slices(candidates=cands, chosen=["s0", "s1", "s2", "s3", "zz"])
    assert s.SliceScores(**sc).total == 15


def test_state_holds_paths_only():
    s.EpisodeState(episode_id="e", artifacts={"script": "episodes/e/script.json"})
    with pytest.raises(ValidationError):
        s.EpisodeState(episode_id="e", artifacts={"script": "x" * 1000})


def test_gate_options_and_council():
    with pytest.raises(ValidationError):
        s.GateOptionsFile([{"option_id": "A", "summary": "only one"}])
    with pytest.raises(ValidationError):
        s.CouncilOutput(advisors=[{"advisor": "showrunner", "pick": "A", "verdict": "v"}] * 3,
                        chairman_pick="A", reason="r")


def script(lines, **variety):
    v = {"cold_open_type": "question", "slice_structure": "5", "music": "m", "broll_style": "b", **variety}
    return s.Script(lines=lines, variety=v)


def test_script_qa_checks(tmp_path):
    brief = Brief(guest_name=BriefField(value="G"), must_include=BriefField(value=["Chicago"]),
                  must_avoid=BriefField(value=["politics"]))
    fs = s.Factsheet(guest_name="G", facts=[s.Fact(id="f1", claim="c", source_url="https://x.org")])
    sc = script([line(segment="intro", text="Talk about politics and investing in stocks"),
                 line(id="l2", segment="slice_1", speaker="guest", camera="A5", factual=True, fact_ids=["f9"],
                      text="ok")])
    found = checks.script_qa(sc, fs, brief, tmp_path, "e1")
    text = " | ".join(found)
    assert "f9" in text and "Chicago" in text and "politics" in text and "hook" in text and "sensitive" in text
    ok = script([line(text="Chicago, 1893."), line(id="l2", segment="slice_1", speaker="guest", camera="A5",
                                                   factual=True, fact_ids=["f1"], text="ok")])
    assert checks.script_qa(ok, fs, brief, tmp_path, "e1") == []


def test_variety_check_blocks_near_copies(tmp_path):
    prev = script([line()])
    (tmp_path / "e0").mkdir()
    (tmp_path / "e0" / "script.json").write_text(prev.model_dump_json())
    assert checks.variety(script([line()], music="other"), tmp_path, "e1")  # 3/4 equal -> near-copy
    assert checks.variety(script([line()], music="x", broll_style="y"), tmp_path, "e1") == []
    assert checks.variety(prev, tmp_path, "e0") == []  # never compared with itself
