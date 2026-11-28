#!/usr/bin/env python3
"""Shared model_policy resolution and effort-ceiling enforcement for Gearbox routers."""
from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path
from typing import Any

VALID_POLICIES = {"hybrid", "gemini-heavy", "claude-heavy", "auto", "custom"}
HIGH_EFFORTS = {"high", "xhigh", "max"}

DEFAULT_GEMINI_MODELS = {
    "economy": "gemini-4-hydrogen-low",
    "standard": "gemini-4-neon-medium",
    "frontier": "gemini-4-carbon-high",
}

DEFAULT_CLAUDE_MODELS = {
    "fast": "haiku",
    "standard": "sonnet",
    "deep": "claude-opus-5-5",
}

DEFAULT_GEMINI_DEEP_MODEL = "gemini-4-neon-high"
DEFAULT_GEMINI_CARBON_SAFE_MODEL = "gemini-4-carbon-medium"


def _default_config() -> dict[str, Any]:
    return {
        "model_policy": "hybrid",
        "gemini_models": dict(DEFAULT_GEMINI_MODELS),
        "claude_models": dict(DEFAULT_CLAUDE_MODELS),
    }


def _clean_yaml_scalar(raw: str) -> str:
    """Strip inline YAML comments (outside quotes) and surrounding quotes."""
    value = raw.strip()
    if not value:
        return ""
    if value[0] in {"'", '"'}:
        quote = value[0]
        end = value.find(quote, 1)
        if end != -1:
            return value[1:end].strip()
        return ""
    comment_idx = value.find(" #")
    if comment_idx != -1:
        value = value[:comment_idx]
    elif value.startswith("#"):
        return ""
    return value.strip()


def _extract_frontmatter_lines(text: str) -> list[str] | None:
    """Return lines inside a leading YAML frontmatter block, or None if malformed."""
    if text.startswith("\ufeff"):
        text = text[1:]
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            return lines[1:idx]
    return None


def _normalize_config(raw: dict[str, Any] | None) -> dict[str, Any]:
    cfg = _default_config()
    if not isinstance(raw, dict):
        return cfg

    policy = raw.get("model_policy")
    if isinstance(policy, str) and policy in VALID_POLICIES:
        cfg["model_policy"] = policy

    raw_gemini = raw.get("gemini_models")
    if isinstance(raw_gemini, dict):
        for key in DEFAULT_GEMINI_MODELS:
            val = raw_gemini.get(key)
            if isinstance(val, str) and val.strip():
                cfg["gemini_models"][key] = val.strip()

    raw_claude = raw.get("claude_models")
    if isinstance(raw_claude, dict):
        for key in DEFAULT_CLAUDE_MODELS:
            val = raw_claude.get(key)
            if isinstance(val, str) and val.strip():
                cfg["claude_models"][key] = val.strip()

    return cfg


def load_config_policy(repo_root: Path | None = None) -> dict[str, Any]:
    """Read model_policy, claude_models, and gemini_models from .gearbox/config.md."""
    cfg = _default_config()
    root = Path(repo_root) if repo_root is not None else Path.cwd()
    config_path = root / ".gearbox" / "config.md"
    if not config_path.is_file():
        return cfg

    try:
        text = config_path.read_text(encoding="utf-8")
    except OSError:
        return cfg

    fm_lines = _extract_frontmatter_lines(text)
    if fm_lines is None:
        return cfg

    section: str | None = None
    section_indent: int = 0

    for line in fm_lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue

        indent = len(line) - len(line.lstrip(" "))
        if "\t" in line[:indent]:
            # Malformed YAML indentation; fall back to defaults.
            return _default_config()

        if section is not None and indent > section_indent:
            if ":" not in stripped or stripped.startswith("-"):
                section = None
                continue
            key, _, raw_val = stripped.partition(":")
            key = key.strip()
            val = _clean_yaml_scalar(raw_val)
            if section == "claude_models" and key in DEFAULT_CLAUDE_MODELS and val:
                cfg["claude_models"][key] = val
            elif section == "gemini_models" and key in DEFAULT_GEMINI_MODELS and val:
                cfg["gemini_models"][key] = val
            continue

        section = None
        if indent != 0 or ":" not in stripped:
            continue

        key, _, raw_val = stripped.partition(":")
        key = key.strip()
        val = _clean_yaml_scalar(raw_val)

        if key == "model_policy":
            if val in VALID_POLICIES:
                cfg["model_policy"] = val
        elif key in {"claude_models", "gemini_models"} and not val:
            section = key
            section_indent = indent

    return cfg


def clamp_effort(effort: str | None, allow_high_effort: bool = False) -> str | None:
    """Cap effort/thinking at 'medium' unless allow_high_effort is explicitly True."""
    if effort is None:
        return None
    if not allow_high_effort and effort.lower() in HIGH_EFFORTS:
        return "medium"
    return effort


def _safe_frontier_model(model: str, allow_high_effort: bool = False) -> str:
    """Downgrade a -high frontier model to -medium unless allow_high_effort is True."""
    if not allow_high_effort and model.endswith("-high"):
        if model == DEFAULT_GEMINI_MODELS["frontier"]:
            return DEFAULT_GEMINI_CARBON_SAFE_MODEL
        return f"{model[:-5]}-medium"
    return model


def _map_gemini_model(
    role_tier: str,
    gemini_models: dict[str, str],
    allow_high_effort: bool = False,
) -> str:
    if role_tier == "economy":
        return gemini_models["economy"]
    if role_tier == "standard":
        return gemini_models["standard"]
    if role_tier in {"director", "deep"}:
        return DEFAULT_GEMINI_DEEP_MODEL
    if role_tier in {"frontier_safe", "carbon_medium"}:
        return _safe_frontier_model(gemini_models["frontier"], allow_high_effort=False)
    if role_tier == "frontier":
        return _safe_frontier_model(gemini_models["frontier"], allow_high_effort=allow_high_effort)
    return gemini_models["standard"]


def _map_claude_model(role_tier: str, claude_models: dict[str, str]) -> str:
    if role_tier == "economy":
        return claude_models["fast"]
    if role_tier == "standard":
        return claude_models["standard"]
    if role_tier in {"director", "deep", "frontier", "frontier_safe", "carbon_medium"}:
        return claude_models["deep"]
    return claude_models["standard"]


def resolve_role(
    role_tier: str,
    default_engine: str,
    default_model: str,
    default_effort: str | None = "medium",
    policy: str | None = None,
    allow_high_effort: bool = False,
    config: dict[str, Any] | None = None,
    capability_engine: str | None = None,
) -> tuple[str, str, str | None]:
    """Resolve (engine, model, effort) for a role under the active model_policy."""
    cfg = _normalize_config(config) if config is not None else load_config_policy()
    active_policy = cfg["model_policy"] if policy is None else policy

    engine = default_engine
    model = default_model

    if active_policy == "gemini-heavy":
        if capability_engine == "claude":
            engine = "claude"
            if default_engine != "claude":
                model = _map_claude_model(role_tier, cfg["claude_models"])
        else:
            engine = "gemini"
            model = _map_gemini_model(role_tier, cfg["gemini_models"], allow_high_effort=allow_high_effort)
    elif active_policy == "claude-heavy":
        if capability_engine == "gemini":
            engine = "gemini"
            if default_engine != "gemini":
                model = _map_gemini_model(role_tier, cfg["gemini_models"], allow_high_effort=allow_high_effort)
            elif role_tier in {"frontier_safe", "carbon_medium"}:
                model = _safe_frontier_model(model, allow_high_effort=False)
            elif role_tier == "frontier":
                model = _safe_frontier_model(model, allow_high_effort=allow_high_effort)
        else:
            engine = "claude"
            model = _map_claude_model(role_tier, cfg["claude_models"])
    elif active_policy in {"hybrid", "auto", "custom", None}:
        engine = default_engine
        model = default_model
        if engine == "gemini":
            if role_tier in {"frontier_safe", "carbon_medium"}:
                model = _safe_frontier_model(model, allow_high_effort=False)
            elif role_tier == "frontier":
                model = _safe_frontier_model(model, allow_high_effort=allow_high_effort)

    effort = clamp_effort(default_effort, allow_high_effort)
    return engine, model, effort


def self_test() -> None:
    cfg = _default_config()

    # 1. gemini-heavy mappings
    assert resolve_role("economy", "claude", "haiku", "low", policy="gemini-heavy", config=cfg) == (
        "gemini",
        "gemini-4-hydrogen-low",
        "low",
    )
    assert resolve_role("standard", "claude", "sonnet", "medium", policy="gemini-heavy", config=cfg) == (
        "gemini",
        "gemini-4-neon-medium",
        "medium",
    )
    assert resolve_role("director", "claude", "claude-opus-5-5", "high", policy="gemini-heavy", config=cfg) == (
        "gemini",
        "gemini-4-neon-high",
        "medium",
    )
    assert resolve_role("deep", "claude", "claude-opus-5-5", "high", policy="gemini-heavy", allow_high_effort=True, config=cfg) == (
        "gemini",
        "gemini-4-neon-high",
        "high",
    )
    assert resolve_role("frontier", "claude", "claude-opus-5-5", "high", policy="gemini-heavy", config=cfg) == (
        "gemini",
        "gemini-4-carbon-medium",
        "medium",
    )
    assert resolve_role(
        "frontier", "claude", "claude-opus-5-5", "high", policy="gemini-heavy", allow_high_effort=True, config=cfg
    ) == (
        "gemini",
        "gemini-4-carbon-high",
        "high",
    )
    assert resolve_role(
        "frontier_safe", "claude", "claude-opus-5-5", "high", policy="gemini-heavy", allow_high_effort=True, config=cfg
    ) == (
        "gemini",
        "gemini-4-carbon-medium",
        "high",
    )
    assert resolve_role(
        "frontier",
        "claude",
        "claude-opus-5-5",
        "low",
        policy="gemini-heavy",
        config={"model_policy": "gemini-heavy", "gemini_models": {"frontier": "gemini-4-carbon-low"}},
    ) == (
        "gemini",
        "gemini-4-carbon-low",
        "low",
    )
    assert resolve_role(
        "frontier",
        "claude",
        "claude-opus-5-5",
        "medium",
        policy="gemini-heavy",
        config={"model_policy": "gemini-heavy", "gemini_models": {"frontier": "gemini-4-carbon-medium"}},
    ) == (
        "gemini",
        "gemini-4-carbon-medium",
        "medium",
    )
    # Capability lock overrides mono-provider engine switch
    assert resolve_role(
        "standard", "claude", "sonnet", "medium", policy="gemini-heavy", config=cfg, capability_engine="claude"
    ) == ("claude", "sonnet", "medium")

    # 2. claude-heavy mappings
    assert resolve_role("economy", "gemini", "gemini-4-hydrogen-low", "low", policy="claude-heavy", config=cfg) == (
        "claude",
        "haiku",
        "low",
    )
    assert resolve_role("standard", "gemini", "gemini-4-neon-medium", "medium", policy="claude-heavy", config=cfg) == (
        "claude",
        "sonnet",
        "medium",
    )
    assert resolve_role("director", "gemini", "gemini-4-neon-high", "high", policy="claude-heavy", config=cfg) == (
        "claude",
        "claude-opus-5-5",
        "medium",
    )
    assert resolve_role("frontier", "gemini", "gemini-4-carbon-high", "high", policy="claude-heavy", config=cfg) == (
        "claude",
        "claude-opus-5-5",
        "medium",
    )
    # Capability lock for 3D on Gemini
    assert resolve_role(
        "frontier", "gemini", "gemini-4-carbon-high", "medium", policy="claude-heavy", config=cfg, capability_engine="gemini"
    ) == ("gemini", "gemini-4-carbon-medium", "medium")
    assert resolve_role(
        "frontier",
        "gemini",
        "gemini-4-carbon-high",
        "high",
        policy="claude-heavy",
        allow_high_effort=True,
        config=cfg,
        capability_engine="gemini",
    ) == ("gemini", "gemini-4-carbon-high", "high")

    # 3. hybrid preserves defaults (and still clamps effort and frontier -high)
    assert resolve_role("director", "claude", "claude-opus-5-5", "high", policy="hybrid", config=cfg) == (
        "claude",
        "claude-opus-5-5",
        "medium",
    )
    assert resolve_role("standard", "gemini", "gemini-4-neon-medium", "medium", policy="hybrid", config=cfg) == (
        "gemini",
        "gemini-4-neon-medium",
        "medium",
    )
    assert resolve_role("frontier", "gemini", "gemini-4-carbon-high", "high", policy="hybrid", config=cfg) == (
        "gemini",
        "gemini-4-carbon-medium",
        "medium",
    )
    assert resolve_role(
        "frontier", "gemini", "gemini-4-carbon-high", "high", policy="hybrid", allow_high_effort=True, config=cfg
    ) == (
        "gemini",
        "gemini-4-carbon-high",
        "high",
    )

    # 4. Missing and malformed .gearbox/config.md fall back to hybrid + medium effort
    with tempfile.TemporaryDirectory() as tmp:
        tmp_path = Path(tmp)
        missing_cfg = load_config_policy(tmp_path)
        assert missing_cfg["model_policy"] == "hybrid"
        assert missing_cfg["gemini_models"] == DEFAULT_GEMINI_MODELS
        assert missing_cfg["claude_models"] == DEFAULT_CLAUDE_MODELS
        assert resolve_role("director", "claude", "claude-opus-5-5", "high", config=missing_cfg) == (
            "claude",
            "claude-opus-5-5",
            "medium",
        )

        # Malformed (no closing frontmatter)
        gb_dir = tmp_path / ".gearbox"
        gb_dir.mkdir(parents=True, exist_ok=True)
        (gb_dir / "config.md").write_text("---\nmodel_policy: gemini-heavy\n", encoding="utf-8")
        malformed_cfg = load_config_policy(tmp_path)
        assert malformed_cfg["model_policy"] == "hybrid"
        assert resolve_role("director", "claude", "claude-opus-5-5", "xhigh", config=malformed_cfg) == (
            "claude",
            "claude-opus-5-5",
            "medium",
        )

        # Malformed (invalid policy value)
        (gb_dir / "config.md").write_text("---\nmodel_policy: invalid-mode\n---\n", encoding="utf-8")
        invalid_cfg = load_config_policy(tmp_path)
        assert invalid_cfg["model_policy"] == "hybrid"

        # Valid config.md parsing
        (gb_dir / "config.md").write_text(
            "---\n"
            "model_policy: gemini-heavy # enforced\n"
            "claude_models:\n"
            "  fast: haiku\n"
            "  standard: 'sonnet'\n"
            "  deep: \"opus\"\n"
            "gemini_models:\n"
            "  economy: gemini-4-hydrogen-low\n"
            "  standard: gemini-4-neon-medium\n"
            "  frontier: custom-carbon-id\n"
            "---\n"
            "# Notes\n",
            encoding="utf-8",
        )
        parsed_cfg = load_config_policy(tmp_path)
        assert parsed_cfg["model_policy"] == "gemini-heavy"
        assert parsed_cfg["claude_models"]["deep"] == "opus"
        assert parsed_cfg["gemini_models"]["frontier"] == "custom-carbon-id"
        assert resolve_role("frontier", "claude", "claude-opus-5-5", "medium", config=parsed_cfg) == (
            "gemini",
            "custom-carbon-id",
            "medium",
        )

    # 5. clamp_effort checks
    assert clamp_effort("high", False) == "medium"
    assert clamp_effort("xhigh", False) == "medium"
    assert clamp_effort("max", False) == "medium"
    assert clamp_effort("high", True) == "high"
    assert clamp_effort("medium", False) == "medium"
    assert clamp_effort("low", False) == "low"
    assert clamp_effort(None, False) is None

    print("PASS: policy_resolver self-test")


def main() -> None:
    ap = argparse.ArgumentParser(description="Resolve Gearbox model_policy and effort ceiling.")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--role-tier", choices=["economy", "standard", "director", "deep", "frontier"], default="standard")
    ap.add_argument("--default-engine", default="gemini")
    ap.add_argument("--default-model", default=DEFAULT_GEMINI_MODELS["standard"])
    ap.add_argument("--default-effort", default="medium")
    ap.add_argument("--policy", choices=sorted(VALID_POLICIES), default=None)
    ap.add_argument("--allow-high-effort", action="store_true")
    ap.add_argument("--capability-engine", choices=["gemini", "claude"], default=None)
    ap.add_argument("--repo-root", default=None)
    args = ap.parse_args()

    if args.self_test:
        self_test()
        return

    cfg = load_config_policy(Path(args.repo_root) if args.repo_root else None)
    engine, model, effort = resolve_role(
        role_tier=args.role_tier,
        default_engine=args.default_engine,
        default_model=args.default_model,
        default_effort=args.default_effort,
        policy=args.policy,
        allow_high_effort=args.allow_high_effort,
        config=cfg,
        capability_engine=args.capability_engine,
    )
    print(
        json.dumps(
            {
                "policy": args.policy or cfg["model_policy"],
                "role_tier": args.role_tier,
                "engine": engine,
                "model": model,
                "effort": effort,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
