# Gearbox on Antigravity

Gemini is the primary orchestrator; worker, director, and reviewer providers are resolved strictly from `.gearbox/config.md` `model_policy` (`hybrid`, `gemini-heavy`, `claude-heavy`, `auto`, `custom`). In `hybrid`, Claude Code serves as the independent architecture challenger, creative director and reviewer; in `gemini-heavy` and `claude-heavy`, routing is 100% mono-provider (including directors—using `gemini-4-neon-high` for director/Opus roles in `gemini-heavy`—and fresh same-provider review, except hard capability locks). Main control-plane must not write product files. Use `scripts/gemini_claude_router.py` (and `scripts/route_task.py`) to select routes with default `effort <= medium` (escalating above `medium` only for extremely complex tasks with explicit user authorization), then isolated worktrees and approved worker packets. `model: inherit` and any call to `invoke_subagent` (regardless of `Model` argument) are strictly forbidden during Gearbox runs. All delegation—workers, directors, reviewers, and researchers/inspectors—must go through Gearbox routers and worker scripts (`scripts/gemini_worker.py`, `scripts/claude_review_worker.py`) with an explicit router-resolved model. No previous provider runtime calls in Antigravity mode.

Before invoking a legacy skill, read its `SKILL.md` and the relevant Gearbox references. Legacy previous provider or Claude-only orchestration instructions are not executable here until adapted; report `MIGRATION_BLOCKED` rather than silently bypassing capabilities or review policy.

For 3D require actual Blender/Godot access on the Gemini worker and an independent review. Confirm model IDs with `agy models`; defaults in the new router are candidates, not proof of availability. Never use `--dangerously-skip-permissions`. Check `/hooks` for the native guard before running an orchestrated skill. If missing, block.

For independent Claude review (when selected by `hybrid`, `claude-heavy`, or `custom`), dispatch `python3 scripts/claude_review_worker.py` from a fresh, clean review worktree with a focused prompt. This is read-only (`--permission-mode plan` and read-only tool allowlist), and checks repository integrity after execution. Do not reuse the producer's conversation. In `gemini-heavy`, run a fresh, isolated read-only Gemini review instead—never block `gemini-heavy` for lacking Claude, and never block `claude-heavy` for lacking Gemini on non-3D tasks.

## Architecture decision routing

All architecture routing obeys `model_policy` and the default `effort <= medium` ceiling (user-authorized escalation only):

- In `hybrid`: prefer Gemini Neon for ordinary/reversible architecture; route `risk=critical` or `complexity=high` primary design to configured Gemini Carbon (`frontier`) and require a fresh independent Claude Opus adversarial review before acceptance (block if Claude is unavailable).
- In `gemini-heavy`: route 100% on Gemini (`gemini-4-neon-high` for director/Opus roles when configured) with a fresh independent Gemini adversarial review; do not block for lacking Claude.
- In `claude-heavy`: route 100% on Claude with a fresh independent Claude adversarial review; do not block for lacking Gemini on non-3D tasks.

In all policies, the fresh reviewer challenges assumptions, invariants, alternatives, migration/rollback and operational consequences. Gearbox adjudicates using specs, code and tests, not model agreement. Gemini 4 model identifiers in the preview are illustrative: verify installed IDs with `agy models` and persist explicit overrides before live execution.
