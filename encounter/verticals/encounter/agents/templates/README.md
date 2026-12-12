# Agent templates (Part A4 → M3)

Starting templates for the §19.1 agent company, copied unedited from two pinned repos.
They are **not** loaded by Claude Code from here. In M3 each is rewritten to spec §20.3
(role, inputs, outputs with schema, tools allowed, skills used, reviewer, definition of
done) and moved to `.claude/agents/<role>.md`. Unedited generic agents in `.claude/agents/`
would be offered in every session and burn Claude Pro usage (§19.4).

| §19.1 role | Source repo | Template file |
|---|---|---|
| tech-lead | VoltAgent/awesome-claude-code-subagents | `categories/04-quality-security/architect-reviewer.md` |
| backend-engineer | VoltAgent/awesome-claude-code-subagents | `categories/02-language-specialists/fastapi-developer.md` |
| frontend-engineer | VoltAgent/awesome-claude-code-subagents | `categories/01-core-development/frontend-developer.md` |
| qa-engineer | VoltAgent/awesome-claude-code-subagents | `categories/04-quality-security/qa-expert.md` |
| devops | VoltAgent/awesome-claude-code-subagents | `categories/03-infrastructure/devops-engineer.md` |
| code-reviewer | VoltAgent/awesome-claude-code-subagents | `categories/04-quality-security/code-reviewer.md` |
| ceo | msitarzewski/agency-agents | `specialized/specialized-chief-of-staff.md` |
| showrunner | msitarzewski/agency-agents | `marketing/marketing-podcast-strategist.md` |
| trend-scout | msitarzewski/agency-agents | `product/product-trend-researcher.md` |
| researcher | msitarzewski/agency-agents | `research/research-synthesist.md` |
| fact-checker | msitarzewski/agency-agents | `testing/testing-evidence-collector.md` |
| qa-standards | msitarzewski/agency-agents | `testing/testing-reality-checker.md` |
| head-writer | msitarzewski/agency-agents | `marketing/marketing-content-creator.md` |
| art-director | msitarzewski/agency-agents | `design/design-brand-guardian.md` |
| producer | msitarzewski/agency-agents | `project-management/project-management-studio-producer.md` |
| editor | msitarzewski/agency-agents | `marketing/marketing-short-video-editing-coach.md` |
| motion-designer | msitarzewski/agency-agents | `design/design-visual-storyteller.md` |
| social-media-manager | msitarzewski/agency-agents | `marketing/marketing-social-media-strategist.md` |
| sales | msitarzewski/agency-agents | `sales/sales-offer-lead-gen-strategist.md` |
| design-critic | msitarzewski/agency-agents | `design/design-ui-finish-gate-reviewer.md` |

**No close template (written from scratch in M3):** script-editor, humanizer (uses the
`humanizer` skill), voice-director, continuity-supervisor, release-manager.

Pins: VoltAgent/awesome-claude-code-subagents@ed74d115b7fb, msitarzewski/agency-agents@dca2ec4dfad6.
