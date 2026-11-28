#!/usr/bin/env python3
"""Explicit Gemini/Claude routing; no legacy provider fallback."""
from __future__ import annotations

import argparse
import json

try:
    from policy_resolver import (
        DEFAULT_GEMINI_CARBON_SAFE_MODEL,
        VALID_POLICIES,
        _safe_frontier_model,
        clamp_effort,
        load_config_policy,
        resolve_role,
    )
except ImportError:
    from scripts.policy_resolver import (
        DEFAULT_GEMINI_CARBON_SAFE_MODEL,
        VALID_POLICIES,
        _safe_frontier_model,
        clamp_effort,
        load_config_policy,
        resolve_role,
    )

MODELS = {
    "economy": "gemini-4-hydrogen-low",
    "standard": "gemini-4-neon-medium",
    "deep": "gemini-4-neon-high",
    "frontier": "gemini-4-carbon-high",
    "frontier_safe": DEFAULT_GEMINI_CARBON_SAFE_MODEL,
}
CRITICAL = {"security", "auth", "concurrency", "persistence", "migration"}
CREATIVE = {"art-direction", "creative-direction"}
ARCHITECTURE = {"architecture", "domain-modeling", "architecture-decision", "architecture-review"}
THREE_D = {"model-3d", "review-3d", "motion-3d"}


def route(
    kind,
    risk="medium",
    complexity="medium",
    gemini=True,
    claude=True,
    capabilities=(),
    models=None,
    policy: str | None = None,
    allow_high_effort: bool = False,
):
    cfg = load_config_policy()
    active_policy = cfg["model_policy"] if policy is None else policy
    models = {**MODELS, **(models or {})}
    resolve_cfg = {
        "model_policy": active_policy,
        "gemini_models": {
            "economy": models["economy"],
            "standard": models["standard"],
            "frontier": models["frontier"],
        },
        "claude_models": dict(cfg["claude_models"]),
    }

    if kind in CREATIVE:
        provider, model, reviewer = "claude", "claude-opus-5-5", "gemini"
        role_tier, default_effort, review_tier = "director", "high", "deep"
    elif kind in ARCHITECTURE:
        # Ordinary, reversible design stays on Neon. Critical/high-complexity
        # design uses Carbon (medium by default, high only with allow_high_effort=True)
        # with an independent Opus adversarial review.
        provider = "gemini"
        is_critical_arch = risk == "critical" or complexity == "high"
        model = _safe_frontier_model(models["frontier"], allow_high_effort) if is_critical_arch else models["standard"]
        reviewer = "claude"
        role_tier = "frontier" if is_critical_arch else "standard"
        default_effort = "high" if is_critical_arch else "medium"
        review_tier = "deep" if is_critical_arch else "standard"
    elif kind in THREE_D:
        provider, model, reviewer = "gemini", _safe_frontier_model(models["frontier"], allow_high_effort), "gemini"
        role_tier, default_effort, review_tier = "frontier", "high", "frontier"
    elif kind in {"docs", "changelog", "metadata", "formatting", "simple-test"} and risk == "low":
        provider, model, reviewer = "gemini", models["economy"], None
        role_tier, default_effort, review_tier = "economy", "low", None
    elif risk == "critical" or complexity == "high" or kind in CRITICAL:
        provider = "gemini"
        model = _safe_frontier_model(models["frontier"], allow_high_effort)
        reviewer = "claude"
        role_tier, default_effort, review_tier = "frontier", "high", "standard"
    else:
        provider, model, reviewer = "gemini", models["standard"], "claude"
        role_tier, default_effort, review_tier = "standard", "medium", "standard"

    requires3d = kind in THREE_D
    review_model = (
        model if reviewer == "gemini" and requires3d
        else (
            models["deep"] if reviewer == "gemini"
            else "claude-opus-5-5" if reviewer == "claude" and (kind in ARCHITECTURE and (risk == "critical" or complexity == "high"))
            else "claude-sonnet-5-5" if reviewer
            else None
        )
    )

    if active_policy == "gemini-heavy":
        provider, model, effort = resolve_role(
            role_tier=role_tier,
            default_engine=provider,
            default_model=model,
            default_effort=default_effort,
            policy="gemini-heavy",
            allow_high_effort=allow_high_effort,
            config=resolve_cfg,
        )
        if reviewer is not None:
            reviewer, review_model, _ = resolve_role(
                role_tier=review_tier or "standard",
                default_engine=reviewer,
                default_model=review_model or models["deep"],
                default_effort="medium",
                policy="gemini-heavy",
                allow_high_effort=allow_high_effort,
                config=resolve_cfg,
            )
    elif active_policy == "claude-heavy":
        cap_engine = "gemini" if requires3d else None
        provider, model, effort = resolve_role(
            role_tier=role_tier,
            default_engine=provider,
            default_model=model,
            default_effort=default_effort,
            policy="claude-heavy",
            allow_high_effort=allow_high_effort,
            config=resolve_cfg,
            capability_engine=cap_engine,
        )
        if reviewer is not None:
            reviewer, review_model, _ = resolve_role(
                role_tier=review_tier or "standard",
                default_engine=reviewer,
                default_model=review_model or "sonnet",
                default_effort="medium",
                policy="claude-heavy",
                allow_high_effort=allow_high_effort,
                config=resolve_cfg,
                capability_engine=cap_engine,
            )
    else:
        effort = clamp_effort(default_effort, allow_high_effort)

    blocked3d = requires3d and not ({"blender", "godot"} & set(capabilities))
    unavailable = not (gemini if provider == "gemini" else claude)
    unavailable_review = (reviewer == "gemini" and not gemini) or (reviewer == "claude" and not claude)
    blocked = unavailable or unavailable_review or blocked3d
    return {
        "task_kind": kind,
        "provider": provider,
        "model": model,
        "effort": effort,
        "review_provider": reviewer,
        "review_model": review_model,
        "independent_review": bool(reviewer),
        "status": "BLOCKED" if blocked else "READY",
        "blocker": "provider/reviewer missing" if unavailable or unavailable_review else
            "Gemini Blender/Godot capability required" if blocked3d else None,
        "model_policy": active_policy,
        "policy": "No legacy provider and no silent provider fallback",
    }


def self_test():
    # Hybrid assertions (existing behavior + Carbon medium/low safe routing)
    assert route("feature", policy="hybrid")["model"] == MODELS["standard"]
    assert route("docs", risk="low", policy="hybrid")["model"] == MODELS["economy"]
    assert route("architecture", policy="hybrid")["provider"] == "gemini"
    assert route("architecture", policy="hybrid")["model"] == MODELS["standard"]
    critical = route("architecture", risk="critical", policy="hybrid")
    assert critical["provider"] == "gemini" and critical["model"] == MODELS["frontier_safe"]
    assert critical["review_provider"] == "claude" and critical["review_model"] == "claude-opus-5-5"
    assert critical["independent_review"] is True
    assert critical["effort"] == "medium"
    critical_high = route("architecture", risk="critical", policy="hybrid", allow_high_effort=True)
    assert critical_high["model"] == MODELS["frontier"] and critical_high["effort"] == "high"
    assert route("domain-modeling", complexity="high", policy="hybrid")["model"] == MODELS["frontier_safe"]
    assert route("domain-modeling", complexity="high", policy="hybrid", allow_high_effort=True)["model"] == MODELS["frontier"]
    assert route("architecture", complexity="high", claude=False, policy="hybrid")["status"] == "BLOCKED"
    assert route("art-direction", policy="hybrid")["provider"] == "claude"
    assert route("architecture", models={"frontier": "my-carbon-id"}, risk="critical", policy="hybrid")["model"] == "my-carbon-id"
    assert route("feature", claude=False, policy="hybrid")["status"] == "BLOCKED"
    assert route("model-3d", policy="hybrid")["status"] == "BLOCKED"
    assert route("model-3d", capabilities=["blender"], policy="hybrid")["model"] == MODELS["frontier_safe"]
    assert route("model-3d", capabilities=["blender"], policy="hybrid", allow_high_effort=True)["model"] == MODELS["frontier"]
    assert route("model-3d", capabilities=["godot"], policy="hybrid")["review_provider"] == "gemini"

    # Security / critical / high-complexity Carbon safe routing assertions
    sec_hybrid = route("security", policy="hybrid")
    assert sec_hybrid["provider"] == "gemini" and sec_hybrid["model"] == "gemini-4-carbon-medium"
    assert sec_hybrid["effort"] == "medium" and sec_hybrid["status"] == "READY"
    sec_hybrid_high = route("security", policy="hybrid", allow_high_effort=True)
    assert sec_hybrid_high["provider"] == "gemini" and sec_hybrid_high["model"] == "gemini-4-carbon-high"
    assert sec_hybrid_high["effort"] == "high"
    sec_low_override = route("security", models={"frontier": "gemini-4-carbon-low"}, policy="hybrid")
    assert sec_low_override["model"] == "gemini-4-carbon-low" and sec_low_override["effort"] == "medium"

    crit_feat = route("feature", risk="critical", policy="hybrid")
    assert crit_feat["provider"] == "gemini" and crit_feat["model"] == "gemini-4-carbon-medium"
    assert crit_feat["effort"] == "medium"
    complex_feat = route("feature", complexity="high", policy="hybrid")
    assert complex_feat["provider"] == "gemini" and complex_feat["model"] == "gemini-4-carbon-medium"
    assert complex_feat["effort"] == "medium"
    complex_feat_high = route("feature", complexity="high", policy="hybrid", allow_high_effort=True)
    assert complex_feat_high["model"] == "gemini-4-carbon-high" and complex_feat_high["effort"] == "high"

    # gemini-heavy assertions (all kinds routed to Gemini; claude=False does NOT block)
    gh_art = route("art-direction", claude=False, policy="gemini-heavy")
    assert gh_art["provider"] == "gemini" and gh_art["model"] == "gemini-4-neon-high"
    assert gh_art["review_provider"] == "gemini" and gh_art["review_model"] == "gemini-4-neon-high"
    assert gh_art["status"] == "READY" and gh_art["effort"] == "medium"

    gh_feat = route("feature", claude=False, policy="gemini-heavy")
    assert gh_feat["provider"] == "gemini" and gh_feat["model"] == MODELS["standard"]
    assert gh_feat["review_provider"] == "gemini" and gh_feat["review_model"] == MODELS["standard"]
    assert gh_feat["status"] == "READY"

    gh_arch = route("architecture", risk="critical", claude=False, policy="gemini-heavy")
    assert gh_arch["provider"] == "gemini" and gh_arch["model"] == MODELS["frontier_safe"]
    assert gh_arch["review_provider"] == "gemini" and gh_arch["review_model"] == MODELS["deep"]
    assert gh_arch["effort"] == "medium" and gh_arch["status"] == "READY"
    gh_arch_high = route("architecture", risk="critical", claude=False, policy="gemini-heavy", allow_high_effort=True)
    assert gh_arch_high["model"] == MODELS["frontier"] and gh_arch_high["effort"] == "high"

    gh_sec = route("security", claude=False, policy="gemini-heavy")
    assert gh_sec["provider"] == "gemini" and gh_sec["model"] == "gemini-4-carbon-medium"
    assert gh_sec["effort"] == "medium" and gh_sec["status"] == "READY"
    gh_sec_high = route("security", claude=False, policy="gemini-heavy", allow_high_effort=True)
    assert gh_sec_high["model"] == "gemini-4-carbon-high" and gh_sec_high["effort"] == "high"

    gh_docs = route("docs", risk="low", claude=False, policy="gemini-heavy")
    assert gh_docs["provider"] == "gemini" and gh_docs["model"] == MODELS["economy"]
    assert gh_docs["review_provider"] is None and gh_docs["status"] == "READY"

    gh_3d = route("model-3d", claude=False, capabilities=["blender"], policy="gemini-heavy")
    assert gh_3d["provider"] == "gemini" and gh_3d["model"] == MODELS["frontier_safe"]
    assert gh_3d["review_provider"] == "gemini" and gh_3d["status"] == "READY"
    gh_3d_high = route("model-3d", claude=False, capabilities=["blender"], policy="gemini-heavy", allow_high_effort=True)
    assert gh_3d_high["model"] == MODELS["frontier"] and gh_3d_high["effort"] == "high"

    # claude-heavy assertions (non-3D routed to Claude; gemini=False does NOT block)
    ch_feat = route("feature", gemini=False, policy="claude-heavy")
    assert ch_feat["provider"] == "claude" and ch_feat["model"] == "sonnet"
    assert ch_feat["review_provider"] == "claude" and ch_feat["review_model"] == "sonnet"
    assert ch_feat["status"] == "READY"

    ch_art = route("art-direction", gemini=False, policy="claude-heavy")
    assert ch_art["provider"] == "claude" and ch_art["model"] == "claude-opus-5-5"
    assert ch_art["review_provider"] == "claude" and ch_art["review_model"] == "claude-opus-5-5"
    assert ch_art["status"] == "READY" and ch_art["effort"] == "medium"

    ch_docs = route("docs", risk="low", gemini=False, policy="claude-heavy")
    assert ch_docs["provider"] == "claude" and ch_docs["model"] == "haiku"
    assert ch_docs["status"] == "READY"

    ch_3d_blocked = route("model-3d", gemini=False, policy="claude-heavy")
    assert ch_3d_blocked["status"] == "BLOCKED"

    print("PASS: Gemini/Claude router self-test")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--task-kind", default="feature")
    ap.add_argument("--risk", choices=["low", "medium", "high", "critical"], default="medium")
    ap.add_argument("--complexity", choices=["low", "medium", "high"], default="medium")
    ap.add_argument("--no-gemini", action="store_true")
    ap.add_argument("--no-claude", action="store_true")
    ap.add_argument("--gemini-capability", action="append", default=[])
    ap.add_argument("--policy", choices=sorted(VALID_POLICIES), default=None)
    ap.add_argument("--allow-high-effort", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        self_test()
        return
    result = route(
        a.task_kind,
        a.risk,
        a.complexity,
        not a.no_gemini,
        not a.no_claude,
        capabilities=a.gemini_capability,
        policy=a.policy,
        allow_high_effort=a.allow_high_effort,
    )
    print(json.dumps(result, indent=2))
    if result["status"] != "READY":
        raise SystemExit(7)


if __name__ == "__main__":
    main()
