"""Agent reviews (spec §19.2, §20.3). Every review is an event:
review.requested -> review.passed | review.changes_requested.

- No agent approves its own work: a reviewer that is also an author raises SelfReviewError.
- An output that fails its schema is a `review.changes_requested` (reviewer "schema"), not a crash.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from navura_core.events import EventLog

SCHEMA_REVIEWER = "schema"


class SelfReviewError(Exception):
    pass


@dataclass
class ReviewResult:
    passed: bool
    findings: list[str] = field(default_factory=list)
    reviewer: str = SCHEMA_REVIEWER


def _authors(author: str | list[str]) -> list[str]:
    return [author] if isinstance(author, str) else list(author)


def schema_errors(model: type[BaseModel], data: Any) -> list[str]:
    try:
        model.model_validate(data)
        return []
    except ValidationError as e:
        return [f"{'.'.join(map(str, err['loc'])) or '(root)'}: {err['msg']}" for err in e.errors()][:20]


class Reviews:
    def __init__(self, log: EventLog):
        self.log = log

    @staticmethod
    def check_independent(author: str | list[str], reviewers: list[str]) -> None:
        own = set(_authors(author)) & set(reviewers)
        if own:
            raise SelfReviewError(f"no agent approves its own work: {sorted(own)} authored it")

    def request(self, *, episode_id: str, stage: str, work: str, author: str | list[str],
                reviewers: list[str], artifacts: list[str] | None = None, task_id: str | None = None) -> None:
        self.check_independent(author, reviewers)
        for r in reviewers:
            self.log.emit("review.requested", actor="system", episode_id=episode_id, stage=stage,
                          summary=f"{r} asked to review the {work} by {', '.join(_authors(author))}",
                          payload={"work": work, "author": _authors(author), "reviewer": r, "task_id": task_id},
                          artifacts=artifacts or [])

    def record(self, *, episode_id: str, stage: str, work: str, author: str | list[str], reviewer: str,
               passed: bool, findings: list[str] | None = None, artifacts: list[str] | None = None) -> ReviewResult:
        if reviewer != SCHEMA_REVIEWER:
            self.check_independent(author, [reviewer])
        findings = findings or []
        self.log.emit("review.passed" if passed else "review.changes_requested", actor="claude"
                      if reviewer != SCHEMA_REVIEWER else "system", status="ok" if passed else "warn",
                      episode_id=episode_id, stage=stage,
                      summary=f"{reviewer} {'passed' if passed else 'asked for changes to'} the {work}"
                      + (f": {findings[0][:120]}" if findings and not passed else ""),
                      payload={"work": work, "author": _authors(author), "reviewer": reviewer, "findings": findings},
                      artifacts=artifacts or [])
        return ReviewResult(passed, findings, reviewer)

    def validate(self, *, episode_id: str, stage: str, work: str, author: str | list[str],
                 model: type[BaseModel], data: Any = None, path: Path | None = None,
                 artifacts: list[str] | None = None) -> ReviewResult:
        """Schema check before handoff. Emits review.changes_requested on failure; silent on success."""
        if path is not None:
            try:
                data = json.loads(Path(path).read_text())
            except (OSError, json.JSONDecodeError) as e:
                return self.record(episode_id=episode_id, stage=stage, work=work, author=author,
                                   reviewer=SCHEMA_REVIEWER, passed=False, findings=[f"unreadable: {e}"],
                                   artifacts=artifacts)
        errs = schema_errors(model, data)
        if errs:
            return self.record(episode_id=episode_id, stage=stage, work=work, author=author,
                               reviewer=SCHEMA_REVIEWER, passed=False, findings=errs, artifacts=artifacts)
        return ReviewResult(True)
