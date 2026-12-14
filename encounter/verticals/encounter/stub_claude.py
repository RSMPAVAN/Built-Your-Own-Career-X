"""Canned Claude answers for stub runs and tests (M3 dry run). Never used for a real episode:
real tasks are done by Claude Code through `enc claude next` / `enc claude done`."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from navura_core.contract import ClaudeTask

SEGMENTS = ["cold_open", "intro", "reveal", "slice_1", "slice_2", "slice_3", "slice_4", "slice_5",
            "rapid_fire", "outro"]


def _brief(root: Path, task: ClaudeTask) -> dict:
    return json.loads((root / task.input["brief_path"]).read_text())


def answer(task: ClaudeTask, root: Path, *, gate_picks: dict[str, str] | None = None) -> dict[str, Any]:
    k, inp = task.kind, task.input
    if k == "research":
        name = _brief(root, task)["guest_name"]["value"]
        slug = name.replace(" ", "_")
        return {"guest_name": name, "facts": [
            {"id": f"f{i}", "claim": f"Stub fact {i} about {name}.", "source_url": f"https://en.wikipedia.org/wiki/{slug}",
             "source_title": "Wikipedia"} for i in range(1, 4)]}
    if k == "slices":
        return {"candidates": [{"id": f"s{i}", "title": f"Slice {i}", "summary": "stub", "fact_ids": ["f1"],
                                "scores": {"surprise": 3, "emotion": 3, "conflict": 2, "occasion_fit": 4,
                                           "visual_potential": 3}} for i in range(1, 11)],
                "chosen": ["s1", "s2", "s3", "s4", "s5"]}
    if k == "script":
        lines = []
        for i, seg in enumerate(SEGMENTS):
            guest = seg.startswith("slice")
            lines.append({"id": f"l{i + 1}", "segment": seg, "speaker": "guest" if guest else "anchor",
                          "text": f"Stub line for {seg}.", "camera": "A5" if guest else "A3", "est_seconds": 6.0,
                          "fact_ids": ["f1"] if guest else [], "factual": guest})
        return {"format": inp.get("format", "classic_interview"), "duration_min": inp.get("duration_min") or 10,
                "lines": lines, "variety": {"cold_open_type": "question", "slice_structure": f"five slices {task.episode_id}",
                                            "music": "sitar sting", "broll_style": "archive parallax"}}
    if k == "script_qa":
        return {"script": json.loads((root / inp["script_path"]).read_text()), "fixes": []}
    if k == "shot_plan":
        script = json.loads((root / inp["script_path"]).read_text())
        shots, t = [], 0.0
        for i, ln in enumerate(script["lines"]):
            d = min(ln["est_seconds"], 8.0)
            shots.append({"id": f"sh{i + 1}", "start": t, "end": round(t + d, 2), "type": "talking",
                          "angle": ln["camera"], "speaker": ln["speaker"], "line_id": ln["id"],
                          "source_frame": f"frames/sh{i + 1}.png", "audio_in": t, "duration": d, "transition": "cut"})
            t = round(t + d, 2)
        return {"shots": shots}
    if k == "resolve_guest":  # real mode only: the default is the hint
        return dict(inp["default"])
    if k == "guest_status":  # stub guests are historical unless a test says otherwise
        return {"living": False, "born": "1900", "died": "1980", "source_url": "https://en.wikipedia.org/wiki/Stub"}
    if k == "consent_review":
        return {"approved": True, "granted_by": "the guest", "scope": inp["email"]["scope"]}
    if k == "voice_brief":
        return {"description": f"Warm, unhurried voice of {inp.get('guest_name') or 'the guest'} in middle age, "
                               "clear Indian English, thoughtful pace", "age": "50s", "accent": "Indian English",
                "pace": "measured"}
    if k == "post_copy":
        shorts = inp.get("shorts", [])
        return {"titles": ["Stub title one", "Stub title two", "Stub title three"],
                "description": "Stub description.", "hashtags": ["#TheEncounter"],
                "shorts": [{"short_id": p["id"], "title": f"Stub short {p['id']}", "caption": "stub",
                            "hashtags": ["#shorts"]} for p in shorts],
                "sources": inp.get("sources", [])}
    if k == "gate_pick":
        opts = [o["option_id"] for o in inp["options"]]
        pick = (gate_picks or {}).get(inp["gate_id"], opts[0])
        return {"option_id": pick, "reason": f"stub: {pick} fits the brief best"}
    if k == "review":
        return {"verdicts": [{"reviewer": r, "passed": True, "findings": []} for r in inp["reviewers"]]}
    if k == "council":
        opts = [o["option_id"] for o in inp["options"]]
        pick = (gate_picks or {}).get(inp["gate_id"], opts[0])
        return {"advisors": [{"advisor": a, "pick": pick, "verdict": f"stub verdict from {a}"} for a in inp["advisors"]],
                "chairman_pick": pick, "reason": f"stub: Council agrees on {pick}"}
    if k == "gate_reply":
        return {"text": f"Evidence for {inp['claude_pick']}: stub reply (round {len(inp['rounds'])})."}
    raise ValueError(f"no stub answer for task kind {k}")
