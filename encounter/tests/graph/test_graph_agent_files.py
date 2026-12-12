"""§19.1 agent files (§20.3 sections) and §8 stage skills."""

import re
from pathlib import Path

import pytest

from navura_core.contract import STAGES
from verticals.encounter.company import COUNCIL_ADVISORS, REVIEW_TABLE, ROLES, STAGE_AGENT
from verticals.encounter.graph import skill_of

ROOT = Path(__file__).resolve().parents[2]
AGENTS = ROOT / ".claude" / "agents"
SKILLS = ROOT / ".claude" / "skills"
SECTIONS = ["**Role:**", "**Inputs:**", "**Outputs:**", "**Tools allowed:**", "**Skills:**", "**Reviewer:**",
            "**Definition of done:**"]
KNOWN_TOOLS = {"Read", "Write", "Edit", "Bash", "Grep", "Glob", "WebSearch", "WebFetch"}


def frontmatter(text: str) -> dict[str, str]:
    m = re.match(r"---\n(.*?)\n---\n", text, re.S)
    assert m, "missing frontmatter"
    return dict(line.split(": ", 1) for line in m.group(1).splitlines())


@pytest.mark.parametrize("role", ROLES)
def test_agent_file(role):
    text = (AGENTS / f"{role}.md").read_text()
    fm = frontmatter(text)
    assert fm["name"] == role and fm["description"].startswith("Use ")
    assert set(t.strip() for t in fm["tools"].split(",")) <= KNOWN_TOOLS
    assert len(text.splitlines()) <= 60
    for s in SECTIONS:
        assert s in text, (role, s)
    skills = re.search(r"\*\*Skills:\*\* (.*?) \(in", text).group(1).split(", ")
    for sk in skills:
        assert (SKILLS / sk / "SKILL.md").exists(), (role, sk)
    assert "<!-- template" not in text


def test_only_role_files_in_agents_dir():
    assert {p.stem for p in AGENTS.glob("*.md")} == set(ROLES)


def test_every_graph_agent_has_a_file():
    names = set(STAGE_AGENT.values()) | {r for rule in REVIEW_TABLE.values() for r in rule.reviewers + rule.authors}
    names |= set(COUNCIL_ADVISORS) | {"ceo"}
    assert names <= set(ROLES)


def test_council_described():
    ceo = (AGENTS / "ceo.md").read_text()
    assert "llm-council" in ceo and all(a in ceo for a in COUNCIL_ADVISORS)
    assert "Council" in (AGENTS / "showrunner.md").read_text()


@pytest.mark.parametrize("stage", STAGES + ["release"])
def test_stage_skill(stage):
    p = SKILLS / skill_of(stage) / "SKILL.md"
    text = p.read_text()
    assert frontmatter(text)["name"] == skill_of(stage)
    for s in ["**Purpose:**", "**Inputs:**", "**Exact commands:**", "**Outputs:**", "**Acceptance check:**",
              "**Gate:**", "**Failure fallbacks:**"]:
        assert s in text, (stage, s)
