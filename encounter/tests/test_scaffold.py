"""M0 acceptance: layout §3, governance files, CLAUDE.md §4, .gitignore."""

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

GOVERNANCE = [
    "CLAUDE.md", "CONSTRAINTS.md", "ARCHITECTURE.md", "DECISIONS.md", "FLOW.md", "HANDOVER.md",
    "CHECKLIST.md", "BUGS.md", "ROADMAP.md", "ROLLBACK.md", "DEPENDENCIES.md",
    "DIFFS.md", "ENV.template.md", "MODELS.md", "MENTAL-MODEL.md",
]

DIRS = [
    "assets/raw", "assets/locked/studio", "assets/locked/angles", "assets/locked/anchor",
    "assets/locked/brand", "assets/locked/voice", "library/anchor_reactions", "library/wardrobe",
    "library/guests", "episodes", "navura_core", "verticals/encounter", "gpu_jobs/talking_shot",
    "gpu_jobs/composite", "gpu_jobs/voice_convert", "web/api", "web/app", "data", "render",
    ".claude/agents", ".claude/skills", "tests",
]


def test_fifteen_governance_files():
    assert len(GOVERNANCE) == 15
    missing = [f for f in GOVERNANCE if not (ROOT / f).is_file()]
    assert not missing


@pytest.mark.parametrize("d", DIRS)
def test_layout_dir(d):
    assert (ROOT / d).is_dir()


def test_claude_md_starts_with_spec_section_4():
    spec = (ROOT / "ENCOUNTER_BUILD_SPEC.md").read_text()
    block = spec.split("```markdown\n", 1)[1].split("```", 1)[0]
    assert (ROOT / "CLAUDE.md").read_text().startswith(block)


@pytest.mark.parametrize("entry", [".env", ".venv/", "episodes/*/clips/", "*.wav", "node_modules/"])
def test_gitignore_entry(entry):
    lines = (ROOT / ".gitignore").read_text().splitlines()
    assert entry in lines


def test_env_template_has_names_only():
    text = (ROOT / "ENV.template.md").read_text()
    for line in text.splitlines():
        if "=" in line and line[:1].isupper():
            value = line.split("=", 1)[1].split("#", 1)[0].strip()
            assert value == "", f"value leaked in ENV.template.md: {line.split('=')[0]}"
