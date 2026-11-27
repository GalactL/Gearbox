# Gearbox Antigravity guardrails

Gemini is the orchestrator, not an implementation worker. Delegate product edits to isolated workers with declared owned paths via `scripts/gemini_worker.py`. For any skill or router mentioning Codex, never invoke Codex: use `scripts/gemini_claude_router.py`, `--provider-set gemini-claude`, or `--antigravity`. Require independent cross-provider review (`scripts/claude_review_worker.py`), immutable PR policy, and live MCP capability checks. Missing or inactive security hooks block orchestrated runs.

Architecture: Neon handles routine choices. Critical/high-complexity architecture belongs to Gemini Carbon with a fresh independent Claude Opus review; preserve blocker semantics when either model is unavailable. Keep art direction with Claude. This specialist route overrides generic effort economics, not safety gates.
