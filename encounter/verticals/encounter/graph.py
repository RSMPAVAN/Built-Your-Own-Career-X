"""The Encounter episode graph (spec §14.2, §19.2). One thread per episode.

intake → resolve_guest → [G1] → research* → review → slices* → review → [G2] → script* → script_qa*
→ review → Council → [G3] → guest_look → review → [G4] → voices → review → [G5] → studio_adapter
→ review → [G6] → shot_plan* → review → [G7] → frames → shot_gen → qa ⟲ (≤3 retries/shot) → review
→ [G8] → assemble → review → Council → [G9] → package → review → [G10] → release → review → Council
→ [Release] → END

Two stage modes (verticals/encounter/stages/mode.py, `ENC_STAGE_MODE=stub|real`): in `stub` the
bodies below write small placeholder artifacts (dry run, tests, the website test flow; no spend);
in `real` the deterministic stages run their §8 bodies from verticals/encounter/stages/<stage>.py
and propose real gate options (gates/<gate>.proposed.json). `*` nodes create Claude tasks.
Runtime options (GraphRuntime(options=...)): manual_outfit (bool, default True: studio_adapter
asks the owner for a Nano Banana outfit), qa_failures ({shot_id: n}: QA fails that shot n times).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from navura_core.contract import GATES, Brief, GateOption
from navura_core.gates import REDO
from navura_core.graph_runtime import GraphRuntime, ask_claude, brief_of, run_gate, wait_manual
from navura_core.vertical import register_vertical
from verticals.encounter import checks
from verticals.encounter import schemas as s
from verticals.encounter import stages as real_stages
from verticals.encounter.stages import mode as stage_mode
from verticals.encounter.stages.common import deps, edir, options_key
from verticals.encounter.stages.speech import ensure_speech_profile
from navura_core.voice.speech_profile import style_card
from verticals.encounter.company import (COUNCIL_ADVISORS, COUNCIL_CHAIRMAN, COUNCIL_GATES, GATE_ARTIFACT,
                                         GATE_PICKER, GATE_REDO, REVIEW_TABLE, ReviewRule)

MAX_REVIEW_LOOPS = 2
MAX_QA_RETRIES = 3

# The main line. "gate:x" / "review:x" / "council:x" are generated nodes.
CHAIN: list[str] = [
    "intake", "resolve_guest", "gate:g1_brief",
    "research", "review:factsheet", "slices", "review:slices", "gate:g2_slices",
    "script", "script_qa", "review:script", "council:g3_script", "gate:g3_script",
    "guest_look", "review:guest_look", "gate:g4_guest_image",
    "voices", "review:voices", "gate:g5_guest_voice",
    "studio_adapter", "review:studio", "gate:g6_mood_props_outfit",
    "shot_plan", "review:shot_list", "gate:g7_shot_list",
    "frames", "shot_gen", "qa", "review:shots", "gate:g8_shot_picks",
    "assemble", "review:rough_cut", "council:g9_rough_cut", "gate:g9_rough_cut",
    "package", "review:package", "gate:g10_shorts_thumbs",
    "release", "review:release", "council:release", "gate:release",
]


def node_name(item: str) -> str:
    return item.replace(":", "_")


def skill_of(stage: str) -> str:
    return stage.replace("_", "-")


def _instr(agent: str, stage: str, schema: type[BaseModel], what: str) -> str:
    return (f"Act as .claude/agents/{agent}.md and follow .claude/skills/{skill_of(stage)}/SKILL.md. {what} "
            f"Return JSON matching {schema.__name__} in verticals/encounter/schemas.py.")


def stub_options(gate_id: str, artifact: str | None) -> list[GateOption]:
    paths = [artifact] if artifact else []
    name = GATES[gate_id][0]
    opts = [GateOption(option_id="A", summary=f"{name}: approve as produced", artifact_paths=paths),
            GateOption(option_id="B", summary=f"{name}: the alternative variant", artifact_paths=paths)]
    if gate_id == "g3_script":
        opts.append(GateOption(option_id="C", summary=f"{name}: tighter cut, stronger hook", artifact_paths=paths))
    return opts


class Nodes:
    def __init__(self, rt: GraphRuntime):
        self.rt = rt

    # ---- helpers --------------------------------------------------------------
    def real(self, state: s.EpisodeState) -> bool:
        """True when this episode runs the real stage bodies (pinned per episode, see stages/mode.py)."""
        return stage_mode.resolve(self.rt, state.episode_id, lambda: deps(self.rt).env).mode == "real"

    def gate_options(self, state: s.EpisodeState, gate_id: str) -> list[GateOption]:
        """The options the stage proposed (real mode), else the stub A/B(/C) options."""
        p = state.artifacts.get(options_key(gate_id))
        if p and self.rt.abs(p).exists():
            return [GateOption.model_validate(o) for o in json.loads(self.rt.abs(p).read_text())]
        return stub_options(gate_id, state.artifacts.get(GATE_ARTIFACT[gate_id]))

    @staticmethod
    def rev(state: s.EpisodeState, stage: str) -> int:
        return state.revisions.get(stage, 0)

    def key(self, state: s.EpisodeState, stage: str, kind: str) -> str:
        return f"{state.episode_id}/{stage}/{kind}/r{self.rev(state, stage)}"

    def epath(self, state: s.EpisodeState, rel: str) -> str:
        return f"episodes/{state.episode_id}/{rel}"

    def write(self, ev, rel: str, data: Any, to: str, schema: str | None = None) -> str:
        p = self.rt.abs(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(data, BaseModel):
            text = data.model_dump_json(indent=2)
        elif isinstance(data, str):
            text = data
        else:
            text = json.dumps(data, indent=2)
        p.write_text(text)
        raw = text.encode()
        ev.artifacts.append(rel)
        ev.emit("data.handoff", f"{p.name} handed to {to}",
                payload={"from": ev.stage, "to": to, "path": rel, "bytes": len(raw),
                         "sha256": hashlib.sha256(raw).hexdigest(), "schema": schema})
        return rel

    def load(self, state: s.EpisodeState, name: str) -> Any:
        return json.loads(self.rt.abs(state.artifacts[name]).read_text())

    def brief(self, state: s.EpisodeState) -> Brief:
        return brief_of(self.rt, state.brief_path)

    def step(self, state: s.EpisodeState, stage: str):
        return self.rt.log.step(state.episode_id, stage)

    def ask(self, state: s.EpisodeState, stage: str, kind: str, agent: str, schema: type[BaseModel], what: str,
            input: dict[str, Any], validate=None) -> BaseModel:
        note = state.notes_from_user.get(stage)
        return ask_claude(self.rt, episode_id=state.episode_id, stage=stage, kind=kind, agent=agent,
                          instructions=_instr(agent, stage, schema, what), schema=schema,
                          input={**input, "brief_path": state.brief_path, "note_from_user": note},
                          key=self.key(state, stage, kind), validate=validate)

    # ---- §8 stages (stub bodies inline; real bodies in stages/<stage>.py) ----
    def intake(self, state: s.EpisodeState) -> dict:
        if self.real(state):
            return real_stages.intake.run(self, state)
        with self.step(state, "intake") as ev:
            brief = self.brief(state)
            auto = sum(1 for f in brief.model_dump().values() if f.get("source") == "auto")
            ev.artifacts.append(state.brief_path)
            ev.emit("data.handoff", "brief.json handed to resolve_guest",
                    payload={"from": "intake", "to": "resolve_guest", "path": state.brief_path, "schema": "Brief"})
            ev.summary = f"Brief for {brief.guest_name.value} checked ({auto} fields auto)"
        return {"stage": "intake", "artifacts": {**state.artifacts, "brief": state.brief_path}}

    def resolve_guest(self, state: s.EpisodeState) -> dict:
        if self.real(state):
            return real_stages.resolve_guest.run(self, state)
        with self.step(state, "resolve_guest") as ev:
            gt = self.brief(state).guest_type.value or "human"
            plan = s.GuestPlan(guest_type=gt, embodiment={"human": "the person, seated as guest",
                                                          "object_brand": "product as hero prop + persona",
                                                          "topic": "expert persona + heavy B-roll"}[gt],
                               note=state.notes_from_user.get("resolve_guest") or "")
            rel = self.write(ev, self.epath(state, "guest_plan.json"), plan, "g1_brief", "GuestPlan")
        return {"stage": "resolve_guest", "artifacts": {**state.artifacts, "guest_plan": rel}}

    def research(self, state: s.EpisodeState) -> dict:
        fs = self.ask(state, "research", "research", "researcher", s.Factsheet,
                      "Research the guest from the brief; every fact needs a source URL; apply the context fence.", {})
        with self.step(state, "research") as ev:
            rel = self.write(ev, self.epath(state, "factsheet.json"), fs, "fact-checker", "Factsheet")
            ev.summary = f"Fact sheet with {len(fs.facts)} sourced facts"
        return {"stage": "research", "artifacts": {**state.artifacts, "factsheet": rel}}

    def slices(self, state: s.EpisodeState) -> dict:
        out = self.ask(state, "slices", "slices", "head-writer", s.Slices,
                       "Score 10 candidate slices 1-5 on surprise, emotion, conflict, occasion fit, visual potential; "
                       "choose the top 5.", {"factsheet_path": state.artifacts["factsheet"]})
        with self.step(state, "slices") as ev:
            rel = self.write(ev, self.epath(state, "slices.json"), out, "showrunner", "Slices")
        return {"stage": "slices", "artifacts": {**state.artifacts, "slices": rel}}

    def script(self, state: s.EpisodeState) -> dict:
        brief, fs = self.brief(state), s.Factsheet.model_validate(self.load(state, "factsheet"))
        prof = ensure_speech_profile(edir(self.rt, state.episode_id), str(brief.guest_name.value or "guest"))
        inputs = {"slices_path": state.artifacts["slices"], "factsheet_path": state.artifacts["factsheet"],
                  "format": state.format, "duration_min": brief.duration_min.value}
        how = ("Write the script (~150 wpm x duration, blueprint §8 stage 5, the episode's format); "
               "every factual line cites fact_ids.")
        if prof:  # archive guest: write in their real register (measured from their recording)
            inputs["guest_style_card"] = style_card(prof)
            how += (" The guest's lines follow guest_style_card: their real words, pace and register, "
                    f"about {prof.wpm:.0f} wpm for their lines.")
        out = self.ask(state, "script", "script", "head-writer", s.Script, how, inputs,
                       validate=lambda sc: checks.fact_trace(sc, fs, brief))
        with self.step(state, "script") as ev:
            rel = self.write(ev, self.epath(state, "script.json"), out, "script_qa", "Script")
            ev.summary = f"Script with {len(out.lines)} lines"
        return {"stage": "script", "artifacts": {**state.artifacts, "script": rel}}

    def script_qa(self, state: s.EpisodeState) -> dict:
        brief, fs = self.brief(state), s.Factsheet.model_validate(self.load(state, "factsheet"))
        eps = self.rt.root / "episodes"
        prof = ensure_speech_profile(edir(self.rt, state.episode_id), str(brief.guest_name.value or "guest"))
        findings = checks.script_qa(s.Script.model_validate(self.load(state, "script")), fs, brief, eps,
                                    state.episode_id, profile=prof)
        out = self.ask(state, "script_qa", "script_qa", "head-writer", s.ScriptQAOutput,
                       "Fix every automated finding (fact trace, must_include/avoid, hook, sensitive topics, "
                       "variety, guest speech style) and return the fixed script.",
                       {"script_path": state.artifacts["script"], "findings": findings,
                        **({"guest_style_card": style_card(prof)} if prof else {})})
        remaining = checks.script_qa(out.script, fs, brief, eps, state.episode_id, profile=prof)
        with self.step(state, "script_qa") as ev:
            rel = self.write(ev, self.epath(state, "script.json"), out.script, "script-editor", "Script")
            rep = self.write(ev, self.epath(state, "script_qa.json"),
                             s.ScriptQAReport(passed=not remaining, findings=remaining, fixes=out.fixes),
                             "qa-standards", "ScriptQAReport")
            ev.summary = f"Script QA: {len(findings)} findings, {len(remaining)} left"
        errs = state.errors + [f"script_qa: {f}" for f in remaining]
        return {"stage": "script_qa", "artifacts": {**state.artifacts, "script": rel, "script_qa": rep},
                "errors": errs}

    def guest_look(self, state: s.EpisodeState) -> dict:
        if self.real(state):
            return real_stages.guest_look.run(self, state)
        with self.step(state, "guest_look") as ev:
            name = self.brief(state).guest_name.value
            rel = self.write(ev, self.epath(state, "guest/reference_set/manifest.json"),
                             {"guest": name, "images": [], "stub": True,
                              "note": "M4+: 20-40 real images scored, front/three-quarter/seated refs"},
                             "continuity-supervisor")
        return {"stage": "guest_look", "artifacts": {**state.artifacts, "reference_set": rel}}

    def voices(self, state: s.EpisodeState) -> dict:
        if self.real(state):
            return real_stages.voices.run(self, state)
        with self.step(state, "voices") as ev:
            script = s.Script.model_validate(self.load(state, "script"))
            t, timings = 0.0, []
            for ln in script.lines:
                timings.append({"line_id": ln.id, "speaker": ln.speaker, "start": round(t, 2),
                                "end": round(t + ln.est_seconds, 2)})
                t += ln.est_seconds
            v = self.write(ev, self.epath(state, "guest/voice/voice.json"),
                           {"anchor_voice": "NITHYA_VOICE_ID (locked in M5)", "guest_voice": "stub", "stub": True},
                           "script-editor")
            tm = self.write(ev, self.epath(state, "audio/timings.json"), {"lines": timings, "total": round(t, 2)},
                            "shot_plan")
        return {"stage": "voices", "artifacts": {**state.artifacts, "voice": v, "timings": tm}}

    def studio_adapter(self, state: s.EpisodeState) -> dict:
        if self.real(state):
            return real_stages.studio_adapter.run(self, state)
        uploads: list[str] = []
        if self.rt.options.get("manual_outfit", True):
            mt = wait_manual(self.rt, episode_id=state.episode_id, stage="studio_adapter",
                             title="New outfit for Nithya (Gemini Nano Banana)",
                             prompt="Same face, same studio; change only the clothing to the outfit in the brief.",
                             reference_paths=["assets/locked/anchor/"],
                             key=self.key(state, "studio_adapter", "outfit"))
            uploads = mt.uploads
        with self.step(state, "studio_adapter") as ev:
            brief = self.brief(state)
            bible = s.ContinuityBible(outfit="teal silk saree" if not uploads else "new outfit (manual task)",
                                      jewellery="small gold studs", hair="low bun", mug_position="right of mic",
                                      mic_position="boom arm, left of mouth", light_direction="key left, window rim right",
                                      time_of_day="sunset")
            c = self.write(ev, self.epath(state, "continuity.json"), bible, "continuity-supervisor", "ContinuityBible")
            st = self.write(ev, self.epath(state, "studio.json"),
                            {"lighting_mood": brief.lighting_mood.value, "props": brief.props.value,
                             "lower_third_colour": "teal", "outfit_uploads": uploads, "stub": True}, "g6_mood_props_outfit")
        return {"stage": "studio_adapter", "artifacts": {**state.artifacts, "continuity": c, "studio": st}}

    def shot_plan(self, state: s.EpisodeState) -> dict:
        out = self.ask(state, "shot_plan", "shot_plan", "producer", s.ShotList,
                       "Plan shots: cut every 4-8 s, talking <= 10 s, reactions in long answers, ~18% B-roll, J/L cuts.",
                       {"script_path": state.artifacts["script"], "timings_path": state.artifacts["timings"]})
        with self.step(state, "shot_plan") as ev:
            rel = self.write(ev, self.epath(state, "shots.json"), out, "editor", "ShotList")
            ev.summary = f"{len(out.shots)} shots planned"
        return {"stage": "shot_plan", "artifacts": {**state.artifacts, "shots": rel}}

    def frames(self, state: s.EpisodeState) -> dict:
        if self.real(state):
            return real_stages.frames.run(self, state)
        with self.step(state, "frames") as ev:
            shots = s.ShotList.model_validate(self.load(state, "shots"))
            rel = self.write(ev, self.epath(state, "frames/manifest.json"),
                             {sh.id: sh.source_frame for sh in shots.shots}, "shot_gen")
        return {"stage": "frames", "artifacts": {**state.artifacts, "frames": rel}}

    def shot_gen(self, state: s.EpisodeState) -> dict:
        if self.real(state):
            return real_stages.shot_gen.run(self, state)
        with self.step(state, "shot_gen") as ev:
            shots = s.ShotList.model_validate(self.load(state, "shots"))
            targets = set(state.pending_shots) or {sh.id for sh in shots.shots}
            clips_rel = self.epath(state, "clips/manifest.json")
            clips = json.loads(self.rt.abs(clips_rel).read_text()) if self.rt.abs(clips_rel).exists() else {}
            for sh in shots.shots:
                if sh.id in targets:
                    sh.status = "generated"
                    sh.clip = self.epath(state, f"clips/{sh.id}.mp4")
                    clips[sh.id] = {"path": self.epath(state, f"clips/{sh.id}.mp4"),
                                    "attempt": state.retry_counts.get(sh.id, 0), "stub": True}
            ev.progress(f"generated {len(targets)} shot(s)", shots=sorted(targets))
            sr = self.write(ev, state.artifacts["shots"], shots, "qa", "ShotList")
            cr = self.write(ev, clips_rel, clips, "qa")
        return {"stage": "shot_gen", "pending_shots": [], "artifacts": {**state.artifacts, "shots": sr, "clips": cr}}

    def qa(self, state: s.EpisodeState) -> dict:
        if self.real(state):
            return real_stages.qa.run(self, state)
        fail_plan: dict[str, int] = self.rt.options.get("qa_failures", {})
        retries, errors, pending = dict(state.retry_counts), list(state.errors), []
        with self.step(state, "qa") as ev:
            shots = s.ShotList.model_validate(self.load(state, "shots"))
            for sh in shots.shots:
                if sh.status != "generated":
                    continue
                if fail_plan.get(sh.id, 0) > retries.get(sh.id, 0):
                    retries[sh.id] = retries.get(sh.id, 0) + 1
                    give_up = retries[sh.id] > MAX_QA_RETRIES
                    sh.status = "qa_fail"
                    ev.emit("qa.failed", f"Shot {sh.id} failed QA" + (" for good" if give_up else
                            f", regenerating ({retries[sh.id]}/{MAX_QA_RETRIES})"), status="warn",
                            payload={"shot_id": sh.id, "retry": retries[sh.id], "scores": {"face_sim": 0.4}})
                    if give_up:
                        errors.append(f"qa: shot {sh.id} failed after {MAX_QA_RETRIES} retries")
                    else:
                        pending.append(sh.id)
                else:
                    sh.status = "qa_pass"
                    ev.emit("qa.passed", f"Shot {sh.id} passed QA",
                            payload={"shot_id": sh.id, "scores": {"face_sim": 0.92, "lipsync": 0.8}})
            rel = self.write(ev, state.artifacts["shots"], shots, "continuity-supervisor", "ShotList")
        return {"stage": "qa", "retry_counts": retries, "errors": errors, "pending_shots": pending,
                "route": "retry" if pending else "next", "artifacts": {**state.artifacts, "shots": rel}}

    def assemble(self, state: s.EpisodeState) -> dict:
        if self.real(state):
            return real_stages.assemble.run(self, state)
        with self.step(state, "assemble") as ev:
            shots = s.ShotList.model_validate(self.load(state, "shots"))
            rel = self.write(ev, self.epath(state, "out/rough_cut.json"),
                             {"proxy": self.epath(state, "out/rough_cut_540p.mp4"), "shots": len(shots.shots),
                              "loudness_lufs": -14, "captions": False, "stub": True}, "showrunner")
        return {"stage": "assemble", "artifacts": {**state.artifacts, "rough_cut": rel}}

    def package(self, state: s.EpisodeState) -> dict:
        if self.real(state):
            return real_stages.package.run(self, state)
        with self.step(state, "package") as ev:
            n = self.brief(state).num_shorts.value or 8
            checklist = ["YouTube: Altered content = Yes", "Instagram: AI label on every post",
                         "Instagram: AI-generated profile label", "Facebook: AI-generated Page label"]
            pkg = self.write(ev, self.epath(state, "out/package.json"),
                             {"shorts": [self.epath(state, f"out/shorts/short_{i + 1}.mp4") for i in range(n)],
                              "thumbs": [self.epath(state, f"out/thumbs/thumb_{i + 1}.png") for i in range(3)],
                              "platform_checklist": checklist, "stub": True}, "humanizer")
            self.write(ev, self.epath(state, "out/post_copy.md"),
                       "# Post copy (stub)\n\n" + "\n".join(f"- [ ] {c}" for c in checklist) + "\n", "humanizer")
        return {"stage": "package", "artifacts": {**state.artifacts, "package": pkg}}

    def release(self, state: s.EpisodeState) -> dict:
        if self.real(state):  # M10 builds the release tracker; until then the owner ticks the checklist
            with self.step(state, "release") as ev:
                ev.emit("stage.progress", "Release checklist is manual until M10: tick it at the Release gate",
                        status="warn", payload={"owner_action": "check labels, audio rights and sources before posting"})
                rel = self.write(ev, self.epath(state, "release.json"),
                                 {"checklist": {"labels": None, "content_id_safe_audio": None,
                                                "sources_in_description": None},
                                  "scheduled_for": None, "manual": True, "stub": False}, "qa-standards")
            return {"stage": "release", "artifacts": {**state.artifacts, "release": rel}}
        with self.step(state, "release") as ev:
            rel = self.write(ev, self.epath(state, "release.json"),
                             {"checklist": {"labels": True, "content_id_safe_audio": True, "sources_in_description": True},
                              "scheduled_for": None, "stub": True}, "qa-standards")
        return {"stage": "release", "artifacts": {**state.artifacts, "release": rel}}

    # ---- reviewer nodes (§19.2) -----------------------------------------------
    def make_review(self, work: str):
        rule: ReviewRule = REVIEW_TABLE[work]

        def review(state: s.EpisodeState) -> dict:
            eid, art = state.episode_id, state.artifacts.get(rule.artifact)
            arts = [art] if art else []
            if rule.schema and art:
                res = self.rt.reviews.validate(episode_id=eid, stage=rule.stage, work=work, author=list(rule.authors),
                                               model=rule.schema, path=self.rt.abs(art), artifacts=arts)
                if not res.passed:
                    return self._send_back(state, rule, res.findings)

            def on_create(task):
                self.rt.reviews.request(episode_id=eid, stage=rule.stage, work=work, author=list(rule.authors),
                                        reviewers=list(rule.reviewers), artifacts=arts, task_id=task.id)

            def validate(out: s.ReviewOutput) -> list[str]:
                got = sorted(v.reviewer for v in out.verdicts)
                return [] if got == sorted(rule.reviewers) else [f"verdicts needed from {sorted(rule.reviewers)}, got {got}"]

            out = ask_claude(self.rt, episode_id=eid, stage=rule.stage, kind="review", agent="+".join(rule.reviewers),
                             instructions=(f"Review the {work} by {', '.join(rule.authors)} as "
                                           + ", ".join(f".claude/agents/{r}.md" for r in rule.reviewers)
                                           + ". Read summaries and diffs, not whole files (§19.4). "
                                             "Return JSON matching ReviewOutput in verticals/encounter/schemas.py."),
                             input={"work": work, "artifact": art, "authors": list(rule.authors),
                                    "reviewers": list(rule.reviewers), "gate": rule.gate},
                             schema=s.ReviewOutput, key=self.key(state, rule.stage, f"review_{work}"),
                             on_create=on_create, validate=validate)
            findings = []
            for v in out.verdicts:
                self.rt.reviews.record(episode_id=eid, stage=rule.stage, work=work, author=list(rule.authors),
                                       reviewer=v.reviewer, passed=v.passed, findings=v.findings, artifacts=arts)
                if not v.passed:
                    findings += [f"{v.reviewer}: {f}" for f in v.findings] or [f"{v.reviewer}: changes requested"]
            if findings:
                return self._send_back(state, rule, findings)
            return {"stage": f"review_{work}", "route": "next"}
        return review

    def _send_back(self, state: s.EpisodeState, rule: ReviewRule, findings: list[str]) -> dict:
        loops_key = f"review:{rule.work}"
        loops = state.revisions.get(loops_key, 0)
        if loops >= MAX_REVIEW_LOOPS:
            return {"stage": f"review_{rule.work}", "route": "next",
                    "errors": state.errors + [f"{rule.work}: open review findings after {loops} loops, owner decides "
                                              f"at the gate: {findings[:3]}"]}
        return {"stage": f"review_{rule.work}", "route": "back",
                "revisions": {**state.revisions, loops_key: loops + 1, rule.stage: self.rev(state, rule.stage) + 1},
                "notes_from_user": {**state.notes_from_user, rule.stage: "Reviewer findings: " + "; ".join(findings)},
                "pending_shots": [] if rule.stage != "shot_gen" else self._all_shots(state)}

    def _all_shots(self, state: s.EpisodeState) -> list[str]:
        return [sh["id"] for sh in self.load(state, "shots")["shots"]] if "shots" in state.artifacts else []

    # ---- Council (G3, G9, Release) --------------------------------------------
    def make_council(self, gate_id: str):
        def council(state: s.EpisodeState) -> dict:
            eid, attempt = state.episode_id, state.gate_attempts.get(gate_id, 1)
            art = state.artifacts.get(GATE_ARTIFACT[gate_id])
            opts = self.gate_options(state, gate_id)
            ids = {o.option_id for o in opts}

            def validate(out: s.CouncilOutput) -> list[str]:
                bad = [p for p in [out.chairman_pick, *(a.pick for a in out.advisors)] if p not in ids]
                return [f"picks must be one of {sorted(ids)}: {bad}"] if bad else []

            out = ask_claude(self.rt, episode_id=eid, stage=gate_id, kind="council", agent=COUNCIL_CHAIRMAN,
                             instructions=("Run the Council (.claude/agents/ceo.md): advisors "
                                           + ", ".join(COUNCIL_ADVISORS) + " each write a short verdict and pick; "
                                           "the CEO chairs and writes Claude's pick. Pattern: .claude/skills/llm-council "
                                           "with 3 advisors, no extra APIs. Return JSON matching CouncilOutput."),
                             input={"gate_id": gate_id, "options": [o.model_dump() for o in opts], "artifact": art,
                                    "advisors": list(COUNCIL_ADVISORS), "chairman": COUNCIL_CHAIRMAN,
                                    "errors": state.errors},
                             schema=s.CouncilOutput, key=f"{eid}/{gate_id}/council/a{attempt}", validate=validate)
            p = self.rt.gates.gate_dir(eid) / f"{gate_id}.council.json"
            p.write_text(out.model_dump_json(indent=2))
            rel = self.rt.rel(p)
            self.rt.log.emit("data.handoff", actor="claude", episode_id=eid, stage=gate_id,
                             summary=f"Council verdict for {GATES[gate_id][0]}: {out.chairman_pick}",
                             payload={"from": f"council_{gate_id}", "to": gate_id, "path": rel, "schema": "CouncilOutput"},
                             artifacts=[rel])
            return {"stage": f"council_{gate_id}", "artifacts": {**state.artifacts, f"council_{gate_id}": rel}}
        return council

    # ---- gates (§9) -----------------------------------------------------------
    def make_gate(self, gate_id: str):
        def gate(state: s.EpisodeState) -> dict:
            eid, attempt = state.episode_id, state.gate_attempts.get(gate_id, 1)
            opts = self.gate_options(state, gate_id)
            ids = {o.option_id for o in opts}

            def claude_pick() -> tuple[str, str]:
                if gate_id in COUNCIL_GATES:
                    c = s.CouncilOutput.model_validate(self.load(state, f"council_{gate_id}"))
                    return c.chairman_pick, c.reason
                agent = GATE_PICKER[gate_id]
                out = ask_claude(self.rt, episode_id=eid, stage=gate_id, kind="gate_pick", agent=agent,
                                 instructions=(f"Act as .claude/agents/{agent}.md. Pick the best option for "
                                               f"{GATES[gate_id][0]} with a one-line reason, before the owner is asked "
                                               "(§9). Return JSON matching GatePickOutput."),
                                 input={"gate_id": gate_id, "options": [o.model_dump() for o in opts],
                                        "errors": state.errors},
                                 schema=s.GatePickOutput, key=f"{eid}/{gate_id}/gate_pick/a{attempt}",
                                 validate=lambda o: [] if o.option_id in ids else [f"{o.option_id} not in {sorted(ids)}"])
                return out.option_id, out.reason

            final, note = run_gate(self.rt, episode_id=eid, gate_id=gate_id, attempt=attempt, options=opts,
                                   claude_pick=claude_pick)
            decisions = {**state.gate_decisions, gate_id: final}
            if final == REDO:
                target = GATE_REDO[gate_id]
                return {"stage": gate_id, "route": "redo", "gate_decisions": decisions,
                        "gate_attempts": {**state.gate_attempts, gate_id: attempt + 1},
                        "revisions": {**state.revisions, target: self.rev(state, target) + 1},
                        "notes_from_user": {**state.notes_from_user, target: note or ""},
                        "pending_shots": self._all_shots(state) if target == "shot_gen" else []}
            return {"stage": gate_id, "route": "next", "gate_decisions": decisions}
        return gate


def build_graph(rt: GraphRuntime) -> StateGraph:
    n = Nodes(rt)
    g = StateGraph(s.EpisodeState)
    for item in CHAIN:
        kind, _, arg = item.partition(":")
        fn = {"gate": n.make_gate, "review": n.make_review, "council": n.make_council}[kind](arg) if arg \
            else getattr(n, item)
        g.add_node(node_name(item), fn)
    g.add_edge(START, node_name(CHAIN[0]))
    for i, item in enumerate(CHAIN):
        here = node_name(item)
        nxt = node_name(CHAIN[i + 1]) if i + 1 < len(CHAIN) else END
        kind, _, arg = item.partition(":")
        if kind == "review":
            g.add_conditional_edges(here, lambda st: "back" if st.route == "back" else "next",
                                    {"back": REVIEW_TABLE[arg].stage, "next": nxt})
        elif kind == "gate":
            g.add_conditional_edges(here, lambda st: "redo" if st.route == "redo" else "next",
                                    {"redo": GATE_REDO[arg], "next": nxt})
        elif item == "qa":
            g.add_conditional_edges(here, lambda st: "retry" if st.route == "retry" else "next",
                                    {"retry": "shot_gen", "next": nxt})
        else:
            g.add_edge(here, nxt)
    return g


def initial_state(rt: GraphRuntime, episode_id: str) -> dict:
    rel = f"episodes/{episode_id}/brief.json"
    if not rt.abs(rel).exists():
        raise FileNotFoundError(f"{rel} missing: create the episode first")
    return {"episode_id": episode_id, "brief_path": rel, "format": rt.options.get("format", "classic_interview")}


register_vertical("encounter", build_graph, Brief, list(GATES), initial_state=initial_state)
