# Spec: Enforce `model_policy` across all Gearbox commands and ban `inherit`

- **Date**: 2026-11-28
- **Status**: Accepted (converged from brainstorm; target: user's Gearbox fork)
- **Route**: Architectural

## 1. Problem & Goal

Gearbox exposes `model_policy` (`hybrid`, `gemini-heavy`, `claude-heavy`, `auto`, `custom`) in `.gearbox/config.md` and `--models` flags on front-door skills (`/brainstorm`, `/issue`, `/loop`, `/continue-pr`), but:

1. **Routers ignore `model_policy`**: `scripts/route_task.py`, `scripts/web_design_router.py`, `scripts/product_quality_router.py`, `scripts/game_asset_router.py`, `scripts/gemini_claude_router.py`, `scripts/model_router.py`, and `scripts/review_router.py` do not read `.gearbox/config.md` or accept a policy parameter.
2. **Hardcoded models override policy**: `web-design` / `creative-web` hardcode `web-design-director` / `creative-web-director` to `claude-opus-5-5`, builders to `gemini-4-neon-medium`, and reviewers to `claude`. The same hardcoding affects `product_quality_router.py` (`design-system`, `art-direction`, `audio-design`, `level-design`, `a11y-audit`, `visual-regression`, `content-design`, `experience-perf`), `game_asset_router.py` (`motion-design`, `video-create`, `model-3d`, `review-3d`, `asset-image`, `pixel-art`), `skills/model-3d/SKILL.md`, and specialist `agents/*.md`.
3. **`inherit` bypasses Gearbox**: 18 `agents/*.md` files and `scripts/build_antigravity.py` (`gearbox-inspector.md`) set `model: inherit`, and Antigravity `invoke_subagent` defaults to `Model="inherit"`, letting the runtime pick the parent model instead of Gearbox.

**Goal**: Make `model_policy` the single source of truth for **all** commands, directors, builders, reviewers, and support agents, ensuring 100% `gemini-heavy` or 100% `claude-heavy` execution when selected, and banning `inherit` everywhere.

## 2. Scope

### In scope
- Centralize policy resolution from `.gearbox/config.md` (with `--policy` / `--models` override) and model tier mapping for `gemini-heavy`, `claude-heavy`, `hybrid`, `auto`, and `custom`.
- Update `orchestration-registry.json` and all routers (`route_task.py`, `web_design_router.py`, `product_quality_router.py`, `game_asset_router.py`, `gemini_claude_router.py`, `review_router.py`, `model_router.py`, `final_review_router.py`) to apply `model_policy`.
- Update `agents/*.md`, `skills/*/SKILL.md` (including `model-3d/SKILL.md`, `web-design/SKILL.md`, `creative-web/SKILL.md`), `references/model-routing.md`, `references/control-plane.md`, `GEMINI.md`, and `rules/AGENTS.md`.
- Update `scripts/build_antigravity.py` and `scripts/antigravity_validate.py` (plus router self-tests) to forbid `inherit` and verify policy-driven routing.

### Out of scope
- Changing Antigravity CLI (`agy`) or Claude Code CLI binary internals.
- Modifying repository-specific `.gearbox/config.md` files outside Gearbox's own templates/docs.

## 3. Policy & Model Mapping Semantics

### 3.1 Strict Mono-Provider Policies (`gemini-heavy`, `claude-heavy`) & Thinking/Effort Cap
- **Effort / Thinking ceiling (`medium` max by default)**:
  - All routers and `orchestration-registry.json` defaults cap thinking/effort at **`medium`** (no `high`, `xhigh`, or `max` by default).
  - Escalating beyond `medium` (e.g. `high` / `xhigh` / `max` or `gemini-4-carbon-high`) is reserved strictly for **extremely complex tasks** and **requires explicit user authorization** before dispatch.
- **`gemini-heavy` (100% Gemini)**:
  - All roles (orchestration, directors including `web-design-director` and `creative-web-director`, builders, fresh reviewers, dispatchers, support agents) route to `engine: gemini`.
  - Tier mapping (with `effort <= medium` unless explicitly authorized):
    - Director / Opus / Deep (`claude-opus-5-5`, `opus`) → `gemini-4-neon-high` (or `gemini-4-neon-medium` when thinking is capped to `medium`; `high` thinking only with user authorization)
    - Standard (`sonnet`) → `gemini-4-neon-medium` (`effort: medium`)
    - Economy / Fast (`haiku`) → `gemini-4-hydrogen-low` (`effort: low`)
    - 3D / Frontier (`model-3d`, `review-3d`, `motion-design --three-d`, exceptional escalation) → `gemini-4-carbon-high` (requires explicit user authorization when escalating beyond `medium` thinking)
  - Reviews use a **fresh Gemini worker** (`gemini_worker.py --kind review`) rather than requiring Claude.
- **`claude-heavy` (100% Claude)**:
  - All roles route to `engine: claude` unless a required external capability (e.g. `blender`/`godot` for 3D) is available exclusively on Gemini.
  - Tier mapping:
    - Director / Frontier / Deep (`gemini-4-carbon-high`, `gemini-4-neon-high`, `claude-opus-5-5`) → `claude-opus-5-5` (or configured `claude_models.deep`)
    - Standard (`gemini-4-neon-medium`) → `sonnet` (or configured `claude_models.standard`)
    - Economy (`gemini-4-hydrogen-low`) → `haiku` (or configured `claude_models.fast`)
  - Reviews use a **fresh Claude worker** (`claude_review_worker.py`) rather than requiring Gemini.
- **`hybrid`** (default when no policy is forced): retains current cross-provider separation (Claude directors/reviewers, Gemini builders/3D, opposite-provider task reviews).
- **`custom`**: resolves allowed models and role constraints from `.gearbox/config.md`.

### 3.2 Ban on `inherit`
- `model: inherit` is forbidden in `agents/*.md` and in `scripts/build_antigravity.py` (including `gearbox-inspector.md`).
- Antigravity orchestration must never dispatch Gearbox tasks with `invoke_subagent(..., Model="inherit")`: every worker, director, reviewer, or inspector must receive an explicit model resolved by Gearbox routers (`gemini_worker.py`, `claude_review_worker.py`, or explicit mapped `Model` when `invoke_subagent` is used for read-only inspection).
- Static validation (`antigravity_validate.py` / `registry_lint.py`) must fail if `model: inherit` appears in generated Antigravity agents or Gearbox agent definitions.

### 3.3 Capability Gate Precedence
- Capability checks (`capabilities.py`, `game_asset_router.py`) remain a hard gate before model selection.
- If a mono-provider policy cannot satisfy a required capability (e.g. `claude-heavy` with `--no-gemini` on `model-3d` needing Gemini Blender/Godot), the router returns `BLOCKED` rather than silently switching providers or falling back to `inherit`.

## 4. Acceptance Criteria

1. Running `route_task.py`, `web_design_router.py`, `product_quality_router.py`, `game_asset_router.py`, `gemini_claude_router.py`, and `review_router.py` with `--policy gemini-heavy` resolves **every** role (including `web-design-director`, `creative-web-director`, `art-director`, `design-system`, `audio-design`, `level-design`, `motion-design`, `video-create`, `a11y-audit`, `visual-regression`, `content-design`, `experience-perf`, and reviewers) to Gemini (`gemini-4-neon-high` for director/Opus roles, `gemini-4-neon-medium` for standard, `gemini-4-hydrogen-low` for economy, `gemini-4-carbon-high` for 3D).
2. Running the same routers with `--policy claude-heavy` resolves **every** non-3D-blocked role to Claude (`claude-opus-5-5` / `sonnet` / `haiku`).
3. When `.gearbox/config.md` sets `model_policy: gemini-heavy` or `claude-heavy` and no `--policy` flag is passed, routers automatically read `.gearbox/config.md` and apply it.
4. Zero occurrences of `model: inherit` remain in `agents/*.md` or `scripts/build_antigravity.py` output, and `antigravity_validate.py --self-test` enforces this invariant.
5. `GEMINI.md`, `rules/AGENTS.md`, `references/model-routing.md`, and `references/control-plane.md` consistently document mono-provider `gemini-heavy` / `claude-heavy` without false cross-provider blockers.
6. All router `--self-test` suites, `registry_lint.py --self-test`, `antigravity_validate.py --self-test`, and `build_antigravity.py --self-test` pass.

## 5. Verification Plan

- Run `--self-test` on all modified scripts: `route_task.py`, `web_design_router.py`, `product_quality_router.py`, `game_asset_router.py`, `gemini_claude_router.py`, `review_router.py`, `model_router.py`, `final_review_router.py`, `registry_lint.py`, `antigravity_validate.py`, `build_antigravity.py`.
- Verify `git grep "model: inherit" -- agents/` returns 0 matches and built Antigravity distribution contains no `inherit`.
