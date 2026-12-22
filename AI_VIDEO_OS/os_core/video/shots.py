"""Shot plan. Every number is a whole frame and the shots cover the programme with no gap.

A long turn becomes talk / insert / talk ... cut at real pauses. The speaker is on screen when a turn starts
and ends; inserts are the listener's reaction or b-roll, whichever is further below its target share."""
from __future__ import annotations

from collections.abc import Callable

from os_core.config import Profile

MIN_SHOT, INSERT = 1.8, (2.4, 5.0)


def _nearest(t: float, options: list[float], lo: float, hi: float) -> float:
    ok = [p for p in options if lo <= p <= hi and abs(p - t) <= 1.5]
    return min(ok, key=lambda p: abs(p - t)) if ok else min(max(t, lo), hi)


def split_turn(a: float, b: float, pauses: list[float], profile: Profile) -> list[tuple[str, float, float]]:
    """[("talk"|"insert", start, end)] for one turn."""
    length, share, top = b - a, profile.split_reaction + profile.split_broll, profile.max_talking_s
    if length < 6:
        return [("talk", a, b)]
    n = max(1, round(length * share / 3.6))
    ins = min(max(length * share / n, INSERT[0]), INSERT[1])
    while n > 1 and (length - n * ins) / (n + 1) < MIN_SHOT:
        n -= 1
    out, t = [], a
    for left in range(n, 0, -1):                          # re-plan from where the last cut really landed
        talk = (b - t - left * ins) / (left + 1)
        cut = _nearest(t + talk, pauses, t + MIN_SHOT, min(t + top, b - left * (ins + MIN_SHOT)))
        back = _nearest(cut + ins, pauses, cut + INSERT[0], min(cut + INSERT[1], b - MIN_SHOT))
        out += [("talk", t, cut), ("insert", cut, back)]
        t = back
    return out + [("talk", t, b)]


def plan(timings: dict, cast: dict, profile: Profile, pauses: Callable[[str, float, float], list[float]]) -> list[dict]:
    """cast: {"anchor": {"talk": [frame ids], "listen": [frame ids]}, "guest": {...}, "opening": plate id}"""
    lines, total, fps = timings["lines"], timings["seconds"], profile.fps
    edges = []
    for prev, nxt in zip(lines, lines[1:]):
        gap = nxt["start"] - prev["end"]
        edges.append(nxt["start"] if gap <= 0.08 else max(prev["end"] + 0.04, nxt["start"] - 0.2))
    first = lines[0]["start"] - 0.3
    raw = [("opening", None, None, first)] if first >= 1 else []
    bounds = [first if raw else 0.0, *edges, total]
    done = {"reaction": 0.0, "broll": first if raw else 0.0}
    goal = {"reaction": profile.split_reaction, "broll": profile.split_broll}
    for ln, a, b in zip(lines, bounds, bounds[1:]):
        for kind, s, e in split_turn(a, b, pauses(ln["speaker"], ln["start"], ln["end"]), profile):
            if kind == "insert":
                kind = min(done, key=lambda k: done[k] / goal[k])
                done[kind] += e - s
            raw.append((kind, ln["speaker"], ln["id"], e))

    out, use, last = [], {"anchor": 0, "guest": 0}, 0
    for i, (kind, spk, line, e) in enumerate(raw):
        end = timings["frames"] if i == len(raw) - 1 else round(e * fps)
        shown, asset = None, None
        if kind == "opening":
            asset = cast["opening"]
        elif kind == "talk":
            shown = spk
            asset = cast[spk]["talk"][use[spk] % len(cast[spk]["talk"])]
            use[spk] += 1
        elif kind == "reaction":
            shown = "guest" if spk == "anchor" else "anchor"
            asset = cast[shown]["listen"][0]
        out.append({"id": f"s{i + 1:03d}", "kind": kind, "speaker": spk, "on_screen": shown, "line": line,
                    "asset": asset, "f0": last, "f1": end})
        last = end
    return out


def check(shots: list[dict], timings: dict, profile: Profile) -> list[str]:
    """The $0 gates before any GPU: coverage, talking length, speaker visible, no empty chair under speech."""
    bad, at = [], 0
    for s in shots:
        sec = (s["f1"] - s["f0"]) / profile.fps
        if s["f0"] != at or s["f1"] <= s["f0"]:
            bad.append(f"{s['id']}: gap or overlap at frame {s['f0']}")
        at = s["f1"]
        if s["kind"] == "talk":
            if sec > profile.max_talking_s + 1 / profile.fps:
                bad.append(f"{s['id']}: talking shot is {sec:.1f} s")
            if s["on_screen"] != s["speaker"]:
                bad.append(f"{s['id']}: {s['speaker']} speaks but {s['on_screen']} is shown")
        if s["kind"] == "opening":
            for ln in timings["lines"]:
                if ln["start"] < s["f1"] / profile.fps and ln["end"] > s["f0"] / profile.fps:
                    bad.append(f"{s['id']}: empty chairs while {ln['id']} plays")
    if at != timings["frames"]:
        bad.append(f"plan ends at frame {at}, sound ends at {timings['frames']}")
    for ln in timings["lines"]:
        if not any(s["kind"] == "talk" and s["line"] == ln["id"] for s in shots):
            bad.append(f"{ln['id']}: the speaker is never on screen")
    return bad


def shares(shots: list[dict]) -> dict:
    group = {"talk": "talking", "reaction": "reaction", "broll": "broll", "opening": "broll"}
    out = {"talking": 0, "reaction": 0, "broll": 0}
    for s in shots:
        out[group[s["kind"]]] += s["f1"] - s["f0"]
    return {k: round(v / shots[-1]["f1"], 3) for k, v in out.items()}


def generated_seconds(shots: list[dict], fps: int) -> float:
    return sum(s["f1"] - s["f0"] for s in shots if s["kind"] in ("talk", "reaction")) / fps
