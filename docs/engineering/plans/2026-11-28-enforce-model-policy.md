# Plan: Enforce `model_policy` across all Gearbox commands and ban `inherit`

- **Source spec**: `docs/engineering/specs/2026-11-28-enforce-model-policy.md`
- **Target**: User's Gearbox fork

## 1. Architecture Summary & Key Decisions

Introduce a shared policy-resolution module (`scripts/policy_resolver.py`) that reads `model_policy`, `gemini_models`, and `claude_models` from `.gearbox/config.md` (with explicit `--policy` CLI override) and exposes deterministic `(engine, model, effort)` mapping plus a default `effort <= medium` ceiling. All core and specialist routers consume this resolver instead of hardcoding `claude-opus-5-5`, `sonnet`, `haiku`, or `gemini-4-*`. Simultaneously, remove `model: inherit` from all `agents/*.md` and `scripts/build_antigravity.py`, enforcing the ban in `scripts/antigravity_validate.py`.

## 2. Global Constraints

- **Mono-provider strictness**: `gemini-heavy` routes 100% of roles (directors, builders, fresh reviewers, dispatchers) to Gemini; `claude-heavy` routes 100% to Claude unless a required tool capability exists solely on Gemini. `hybrid` preserves cross-provider separation.
- **Model mapping (`gemini-heavy`)**: Director/Opus/Deep → `gemini-4-neon-high`; Standard (`sonnet`) → `gemini-4-neon-medium`; Economy (`haiku`) → `gemini-4-hydrogen-low`; 3D/Frontier → `gemini-4-carbon-high`.
- **Model mapping (`claude-heavy`)**: Director/Frontier/Deep → `claude-opus-5-5` (or configured `claude_models.deep`); Standard → `sonnet`; Economy → `haiku`.
- **Effort ceiling**: Default maximum effort/thinking is `medium`. Escalating to `high`/`xhigh`/`max` requires explicit `--allow-high-effort` (representing user authorization for extremely complex tasks).
- **No `inherit`**: Zero `model: inherit` in `agents/*.md` or Antigravity build artifacts; `invoke_subagent(..., Model="inherit")` forbidden.
- **Capability gate precedence**: Missing required capability returns `BLOCKED`, never silent provider fallback.

## Review Focus

- Missing or malformed `.gearbox/config.md` -> fall back to `hybrid` with `effort <= medium` (never `inherit` or silent `high` escalation).
- `claude-heavy` + `model-3d`/`review-3d` with Blender/Godot only on Gemini -> return `BLOCKED` if `--no-gemini`, or route strictly per capability gate without silent downgrade.
- `gemini-heavy` review dispatch -> select fresh Gemini review worker (`gemini_worker.py --kind review`), never block on `claude=False`.
- Escalation above `medium` (`high`/`xhigh`/`max`) without `--allow-high-effort` -> clamp to `medium` or emit explicit authorization-required blocker.

## 3. Dependency-Graph Work Units

### T1: Policy resolver & effort-ceiling helper
- **Outcome**: Shared `scripts/policy_resolver.py` reading `.gearbox/config.md` and resolving `(engine, model, effort)` for `gemini-heavy`, `claude-heavy`, `hybrid`, `auto`, `custom` with `medium` effort cap.
- **Owned paths**: `scripts/policy_resolver.py`
- **Dependencies**: None (`ready_when`: immediate)
- **Interfaces**: `load_config_policy(repo_root) -> dict`, `resolve_role(role_tier, default_engine, default_model, default_effort, policy, allow_high_effort=False, config=None) -> tuple[str, str, str]`
- **Required capabilities**: `[]`
- **Verification**: `python3 scripts/policy_resolver.py --self-test` (asserts `gemini-heavy`, `claude-heavy`, `hybrid`, missing config fallback, and `medium` effort clamping).

### T2: Wire policy & effort cap into core routers
- **Outcome**: `model_router.py`, `gemini_claude_router.py`, `review_router.py`, and `final_review_router.py` accept `--policy` / `--allow-high-effort`, read `.gearbox/config.md` by default, cap effort at `medium` unless authorized, and support same-provider fresh review in `gemini-heavy` / `claude-heavy`.
- **Owned paths**: `scripts/model_router.py`, `scripts/gemini_claude_router.py`, `scripts/review_router.py`, `scripts/final_review_router.py`
- **Dependencies**: T1 (`ready_when`: T1 `--self-test` passes)
- **Required capabilities**: `[]`
- **Verification**: `python3 scripts/model_router.py --self-test && python3 scripts/gemini_claude_router.py --self-test && python3 scripts/review_router.py --self-test && python3 scripts/final_review_router.py --self-test`

### T3: Wire policy & effort cap into specialist routers & registry
- **Outcome**: `route_task.py`, `web_design_router.py`, `product_quality_router.py`, and `game_asset_router.py` resolve `web-design-director`, `creative-web-director`, and all `product_quality` / `game_asset` roles through `policy_resolver.py`, honoring `gemini-heavy` / `claude-heavy` and `effort <= medium`.
- **Owned paths**: `orchestration-registry.json`, `scripts/route_task.py`, `scripts/web_design_router.py`, `scripts/product_quality_router.py`, `scripts/game_asset_router.py`
- **Dependencies**: T1 (`ready_when`: T1 `--self-test` passes)
- **Required capabilities**: `[]`
- **Verification**: `python3 scripts/route_task.py --self-test && python3 scripts/web_design_router.py --self-test && python3 scripts/product_quality_router.py --self-test && python3 scripts/game_asset_router.py --self-test && python3 scripts/registry_lint.py --self-test`

### T4: Ban `model: inherit` in agents & Antigravity build/validation
- **Outcome**: Replace `model: inherit` across all 18 `agents/*.md` with explicit default tier models (`sonnet`/`haiku`/`opus` resolved at runtime by policy); update `scripts/build_antigravity.py` so `gearbox-inspector.md` uses an explicit model (not `inherit`); update `scripts/antigravity_validate.py` to fail if `model: inherit` appears in `agents/*.md` or built Antigravity agents.
- **Owned paths**: `agents/*.md`, `scripts/build_antigravity.py`, `scripts/antigravity_validate.py`
- **Dependencies**: None (`ready_when`: immediate)
- **Required capabilities**: `[]`
- **Verification**: `python3 scripts/antigravity_validate.py --self-test && python3 scripts/build_antigravity.py --self-test` and `git grep "model: inherit" -- agents/` returns empty.

### T5: Align skills, rules & references
- **Outcome**: Update `skills/web-design/SKILL.md`, `skills/creative-web/SKILL.md`, `skills/model-3d/SKILL.md`, `skills/setup/SKILL.md`, `skills/issue/SKILL.md`, `skills/loop/SKILL.md`, `references/model-routing.md`, `references/control-plane.md`, `GEMINI.md`, and `rules/AGENTS.md` to document mono-provider `gemini-heavy`/`claude-heavy`, `effort <= medium` ceiling with user-authorized escalation, and the `inherit` / `invoke_subagent(..., Model="inherit")` ban.
- **Owned paths**: `skills/web-design/SKILL.md`, `skills/creative-web/SKILL.md`, `skills/model-3d/SKILL.md`, `skills/setup/SKILL.md`, `skills/issue/SKILL.md`, `skills/loop/SKILL.md`, `references/model-routing.md`, `references/control-plane.md`, `GEMINI.md`, `rules/AGENTS.md`
- **Dependencies**: T2, T3, T4 (`ready_when`: T2, T3, T4 pass)
- **Required capabilities**: `[]`
- **Verification**: `git grep -n "model: inherit" -- agents/ skills/` returns empty; `python3 scripts/antigravity_validate.py` passes.

### T6: Integrated verification
- **Outcome**: Run all self-tests, registry lint, and Antigravity build/validation together to confirm end-to-end consistency.
- **Owned paths**: `[]` (verification-only)
- **Dependencies**: T2, T3, T4, T5 (`ready_when`: all prior tasks pass)
- **Required capabilities**: `[]`
- **Verification**: All `--self-test` commands in T1–T4 + `build_antigravity.py` smoke build pass with exit code 0.

## 4. Provisional Quality Topology

- **Quality profile**: `standard` (`quality_plan_id`: `323ad777d8652e9f0f99667c4a33436089838f62eb430da8a8c3b464262c02a3`)
- **Surfaces**: `runtime_behavior`, `docs`
- **Required specialist UI/asset gates**: None (`NOT_APPLICABLE`)
- **Shared probe groups**: None

## Initial ready frontier

- **T1**: Policy resolver & effort-ceiling helper (`scripts/policy_resolver.py`)
- **T4**: Ban `model: inherit` in agents & Antigravity build/validation (`agents/*.md`, `scripts/build_antigravity.py`, `scripts/antigravity_validate.py`)

## 5. Verification Matrix

| Spec Requirement | Work Unit | Verification |
|---|---|---|
| Routers honor `--policy gemini-heavy` & `claude-heavy` | T1, T2, T3 | `route_task.py`, `web_design_router.py`, `product_quality_router.py`, `game_asset_router.py`, `gemini_claude_router.py`, `review_router.py` `--self-test` |
| Auto-read `.gearbox/config.md` `model_policy` | T1, T2, T3 | `policy_resolver.py --self-test` |
| Effort capped at `medium` unless authorized | T1, T2, T3 | `policy_resolver.py`, `model_router.py`, `web_design_router.py` `--self-test` |
| Zero `model: inherit` in `agents/*.md` & Antigravity | T4 | `antigravity_validate.py --self-test`, `build_antigravity.py --self-test`, `git grep` |
| Docs/rules/skills aligned without false blockers | T5, T6 | `antigravity_validate.py` + `registry_lint.py --self-test` |
