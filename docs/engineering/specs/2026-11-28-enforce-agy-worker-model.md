# Spec: Enforce Exact Gearbox Model via `agy` Workers (Restrict `invoke_subagent` to Read-Only)

- **Date**: 2026-11-28
- **Status**: Accepted (converged from `/gearbox:brainstorm`)
- **Route**: Bounded

## 1. Problem & Goal

In Antigravity, `invoke_subagent` only accepts `Model` values from `inherit | flash_lite | flash | pro` and overrides any concrete Gearbox model ID (such as `gemini-4-neon-medium`). Meanwhile, `agy` CLI natively accepts `--model <exact-id>` and `--effort <level>` (verified via `agy models`), and `scripts/gemini_worker.py` already executes `agy -p ... --model <model>` in an isolated worktree while recording `*.meta.json`.

However, `scripts/antigravity_guard.py` does not currently restrict `invoke_subagent`, `scripts/gemini_worker.py` only supports `implementation` and `review` kinds, and integration gates do not yet verify `*.meta.json` model provenance against the router decision.

**Goal**: Mechanically guarantee that all Gearbox implementation workers, reviewers, and directors execute with the exact router-resolved model via `scripts/gemini_worker.py` / `scripts/claude_review_worker.py`, restricting `invoke_subagent` strictly to read-only exploration (`research`, `gearbox-inspector`).

## 2. Scope

### In scope
- **`scripts/antigravity_guard.py`**: During an active guarded Gearbox run, deny `invoke_subagent` unless:
  1. `Model` is explicitly provided and not `"inherit"`;
  2. `TypeName` is in the read-only allowlist `{"research", "gearbox-inspector"}`;
  3. `Workspace` is omitted or `"inherit"` (no `"branch"` or `"share"`).
- **`scripts/gemini_worker.py`**: Support non-mutating director/plan dispatches (or ensure `--kind review` / a dedicated read-only `--kind` covers director roles cleanly without requiring `--owned-path`), while keeping `--model` mandatory.
- **Model availability & provenance**:
  - Verify the resolved Gemini model ID exists in `agy models` before dispatch when `allow_gemini_default_model` is false, rather than falling back to Antigravity's default model.
  - Verify `*.meta.json` `model` matches the router-resolved model during integration/evidence checks (e.g. `scripts/evidence.py` / `scripts/antigravity_validate.py`).
- **Docs & tests**: Update `references/control-plane.md`, `references/model-routing.md`, and `antigravity_guard.py --self-test` / `gemini_worker.py --self-test` to reflect and enforce this contract.

### Out of scope
- Changing Antigravity's `invoke_subagent` tool schema or `agy` binary behavior.
- Removing `invoke_subagent` for read-only `research` and `gearbox-inspector` calls.

## 3. Acceptance Criteria

1. `scripts/antigravity_guard.py` denies `invoke_subagent` during an active Gearbox run when:
   - `Model` is missing or `"inherit"`;
   - `TypeName` is anything other than `"research"` or `"gearbox-inspector"`;
   - `Workspace` is `"branch"` or `"share"`.
2. `scripts/antigravity_guard.py` allows `invoke_subagent` for `TypeName` in `{"research", "gearbox-inspector"}` with an explicit non-`"inherit"` `Model` and `Workspace="inherit"` (or omitted).
3. Implementation workers, reviewers, and directors route through `scripts/gemini_worker.py` (using `agy --model <exact-id>`) or `scripts/claude_review_worker.py`, never `invoke_subagent`.
4. `*.meta.json` records the dispatched exact `model` (e.g. `gemini-4-neon-medium`) and integration/evidence verification rejects a mismatch or missing model metadata.
5. Preflight checks confirm the resolved model ID is present in `agy models` (failing/blocking rather than silently falling back when `allow_gemini_default_model` is false).
6. `scripts/antigravity_guard.py --self-test`, `scripts/gemini_worker.py --self-test`, and `scripts/antigravity_validate.py --self-test` pass with tests covering the new guard and provenance rules.

## 4. Constraints & Clarification Notes

- **DEDUCED**: `antigravity_guard.py` already blocks main-thread `MUTATIONS` (`write_to_file`, `replace_file_content`, `multi_replace_file_content`) and unapproved `run_command` calls, so restricting `invoke_subagent` to read-only `research` / `gearbox-inspector` makes `gemini_worker.py` / `claude_review_worker.py` the only reachable mutation/review path.
- **ASSUMED**: Reusing `scripts/gemini_worker.py` for read-only director/plan runs (via `--kind` extension or `--kind review` semantics) is preferred over introducing a separate wrapper script.
