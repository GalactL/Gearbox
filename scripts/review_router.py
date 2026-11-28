#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass

try:
    from policy_resolver import VALID_POLICIES, clamp_effort, load_config_policy
except ImportError:
    from scripts.policy_resolver import VALID_POLICIES, clamp_effort, load_config_policy

TIERS = {"bounded", "normal", "deep", "exceptional"}
RISKS = {"low", "medium", "high", "critical"}


@dataclass
class ReviewRoute:
    implementation_engine: str
    review_engine: str
    model_class: str
    model: str
    effort: str
    agent: str | None
    rationale: str


def route(args: argparse.Namespace) -> ReviewRoute:
    impl = args.implementation_engine
    tier = args.task_tier
    risk = args.risk
    active_policy = getattr(args, "policy", None) or load_config_policy()["model_policy"]
    allow_high = bool(getattr(args, "allow_high_effort", False))

    if active_policy == "gemini-heavy":
        if tier == "bounded":
            return ReviewRoute(
                impl, "gemini", "economy", args.hydrogen_model, clamp_effort("low", allow_high) or "low", None,
                "gemini-heavy same-provider review: bounded work is checked by Gemini Hydrogen/low",
            )
        if tier == "normal":
            return ReviewRoute(
                impl, "gemini", "standard", args.neon_model, clamp_effort("medium", allow_high) or "medium", None,
                "gemini-heavy same-provider review: normal work is checked by Gemini Neon/medium",
            )
        if args.escalated:
            effort = clamp_effort("high" if risk == "critical" or args.escalated else "medium", allow_high) or "medium"
            return ReviewRoute(
                impl, "gemini", "frontier", args.carbon_model, effort, None,
                "gemini-heavy same-provider review: escalated work is checked by Gemini Carbon",
            )
        effort = clamp_effort("high", allow_high) or "medium"
        return ReviewRoute(
            impl, "gemini", "deep", "gemini-4-neon-high", effort, None,
            f"gemini-heavy same-provider review: {tier} work is checked by Gemini Neon high",
        )

    if active_policy == "claude-heavy":
        if tier == "bounded":
            return ReviewRoute(
                impl, "claude", "economy", args.haiku_model, clamp_effort("low", allow_high) or "low", "task-reviewer-low",
                "claude-heavy same-provider review: bounded work is checked by Claude Haiku/low",
            )
        if tier == "normal":
            return ReviewRoute(
                impl, "claude", "standard", args.sonnet_model, clamp_effort("medium", allow_high) or "medium", "task-reviewer",
                "claude-heavy same-provider review: normal work is checked by Claude Sonnet/medium",
            )
        if tier == "deep":
            return ReviewRoute(
                impl, "claude", "deep", args.opus_model, clamp_effort("high", allow_high) or "medium", "task-reviewer-high",
                "claude-heavy same-provider review: deep work is checked by Claude Opus",
            )
        return ReviewRoute(
            impl, "claude", "deep", args.opus_model, clamp_effort("xhigh", allow_high) or "medium", "task-reviewer-xhigh",
            "claude-heavy same-provider review: exceptional work is checked by Claude Opus",
        )

    if impl == "claude":
        if tier == "bounded":
            return ReviewRoute(impl, "gemini", "economy", args.hydrogen_model, clamp_effort("low", allow_high) or "low", None,
                               "hybrid cross-provider review: bounded Claude work is checked by Gemini Hydrogen/low")
        if tier == "normal":
            return ReviewRoute(impl, "gemini", "standard", args.neon_model, clamp_effort("medium", allow_high) or "medium", None,
                               "hybrid cross-provider review: normal Claude work is checked by Gemini Neon/medium")
        if tier == "deep":
            return ReviewRoute(impl, "gemini", "standard", args.neon_model, clamp_effort("high", allow_high) or "medium", None,
                               "hybrid cross-provider review: deep Claude work is checked by Gemini Neon/high")
        effort = clamp_effort("high" if risk == "critical" or args.escalated else "medium", allow_high) or "medium"
        return ReviewRoute(impl, "gemini", "frontier", args.carbon_model, effort, None,
                           "hybrid cross-provider review: exceptional Claude work receives an independent Gemini Carbon review")

    if impl == "gemini":
        if tier == "bounded":
            return ReviewRoute(impl, "claude", "economy", args.haiku_model, clamp_effort("low", allow_high) or "low", "task-reviewer-low",
                               "hybrid cross-provider review: bounded Gemini work is checked by Claude Haiku/low")
        if tier == "normal":
            return ReviewRoute(impl, "claude", "standard", args.sonnet_model, clamp_effort("medium", allow_high) or "medium", "task-reviewer",
                               "hybrid cross-provider review: normal Gemini work is checked by Claude Sonnet/medium")
        if tier == "deep":
            return ReviewRoute(impl, "claude", "deep", args.opus_model, clamp_effort("high", allow_high) or "medium", "task-reviewer-high",
                               "hybrid cross-provider review: deep Gemini work is checked by Claude Opus/high")
        return ReviewRoute(impl, "claude", "deep", args.opus_model, clamp_effort("xhigh", allow_high) or "medium", "task-reviewer-xhigh",
                           "hybrid cross-provider review: exceptional Gemini work is checked by Claude Opus/xhigh")

    raise ValueError(f"unsupported implementation engine: {impl}")


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Choose the opposite-provider task reviewer for Gearbox hybrid mode.")
    p.add_argument("--implementation-engine", default="gemini", choices=["claude", "gemini"])
    p.add_argument("--task-tier", default="normal", choices=sorted(TIERS))
    p.add_argument("--risk", default="medium", choices=sorted(RISKS))
    p.add_argument("--escalated", action="store_true")
    p.add_argument("--hydrogen-model", default="gemini-4-hydrogen-low")
    p.add_argument("--neon-model", default="gemini-4-neon-medium")
    p.add_argument("--carbon-model", default="gemini-4-carbon-high")
    p.add_argument("--haiku-model", default="haiku")
    p.add_argument("--sonnet-model", default="sonnet")
    p.add_argument("--opus-model", default="opus")
    p.add_argument("--policy", choices=sorted(VALID_POLICIES), default=None)
    p.add_argument("--allow-high-effort", action="store_true")
    p.add_argument("--json", action="store_true")
    p.add_argument("--self-test", action="store_true")
    return p


def self_test() -> None:
    p = parser()
    cases = [
        # Hybrid cases (with --allow-high-effort where high/xhigh is expected)
        (["--policy", "hybrid", "--implementation-engine", "claude", "--task-tier", "bounded", "--risk", "low"], "gemini", "gemini-4-hydrogen-low", "low", None),
        (["--policy", "hybrid", "--implementation-engine", "claude", "--task-tier", "normal", "--risk", "medium"], "gemini", "gemini-4-neon-medium", "medium", None),
        (["--policy", "hybrid", "--implementation-engine", "claude", "--task-tier", "deep", "--risk", "high", "--allow-high-effort"], "gemini", "gemini-4-neon-medium", "high", None),
        (["--policy", "hybrid", "--implementation-engine", "claude", "--task-tier", "exceptional", "--risk", "critical", "--allow-high-effort"], "gemini", "gemini-4-carbon-high", "high", None),
        (["--policy", "hybrid", "--implementation-engine", "gemini", "--task-tier", "bounded", "--risk", "low"], "claude", "haiku", "low", "task-reviewer-low"),
        (["--policy", "hybrid", "--implementation-engine", "gemini", "--task-tier", "normal", "--risk", "medium"], "claude", "sonnet", "medium", "task-reviewer"),
        (["--policy", "hybrid", "--implementation-engine", "gemini", "--task-tier", "deep", "--risk", "high", "--allow-high-effort"], "claude", "opus", "high", "task-reviewer-high"),
        (["--policy", "hybrid", "--implementation-engine", "gemini", "--task-tier", "exceptional", "--risk", "critical", "--allow-high-effort"], "claude", "opus", "xhigh", "task-reviewer-xhigh"),
        # Medium effort clamping (default without --allow-high-effort)
        (["--policy", "hybrid", "--implementation-engine", "claude", "--task-tier", "deep", "--risk", "high"], "gemini", "gemini-4-neon-medium", "medium", None),
        (["--policy", "hybrid", "--implementation-engine", "gemini", "--task-tier", "exceptional", "--risk", "critical"], "claude", "opus", "medium", "task-reviewer-xhigh"),
        # gemini-heavy cases (always Gemini regardless of implementation_engine, agent=None)
        (["--policy", "gemini-heavy", "--implementation-engine", "gemini", "--task-tier", "bounded", "--risk", "low"], "gemini", "gemini-4-hydrogen-low", "low", None),
        (["--policy", "gemini-heavy", "--implementation-engine", "gemini", "--task-tier", "normal", "--risk", "medium"], "gemini", "gemini-4-neon-medium", "medium", None),
        (["--policy", "gemini-heavy", "--implementation-engine", "gemini", "--task-tier", "deep", "--risk", "high"], "gemini", "gemini-4-neon-high", "medium", None),
        (["--policy", "gemini-heavy", "--implementation-engine", "claude", "--task-tier", "exceptional", "--risk", "critical"], "gemini", "gemini-4-neon-high", "medium", None),
        (["--policy", "gemini-heavy", "--implementation-engine", "gemini", "--task-tier", "exceptional", "--risk", "critical", "--escalated"], "gemini", "gemini-4-carbon-high", "medium", None),
        (["--policy", "gemini-heavy", "--implementation-engine", "gemini", "--task-tier", "exceptional", "--risk", "critical", "--escalated", "--allow-high-effort"], "gemini", "gemini-4-carbon-high", "high", None),
        # claude-heavy cases (always Claude regardless of implementation_engine)
        (["--policy", "claude-heavy", "--implementation-engine", "claude", "--task-tier", "bounded", "--risk", "low"], "claude", "haiku", "low", "task-reviewer-low"),
        (["--policy", "claude-heavy", "--implementation-engine", "claude", "--task-tier", "normal", "--risk", "medium"], "claude", "sonnet", "medium", "task-reviewer"),
        (["--policy", "claude-heavy", "--implementation-engine", "claude", "--task-tier", "deep", "--risk", "high"], "claude", "opus", "medium", "task-reviewer-high"),
        (["--policy", "claude-heavy", "--implementation-engine", "gemini", "--task-tier", "exceptional", "--risk", "critical"], "claude", "opus", "medium", "task-reviewer-xhigh"),
        (["--policy", "claude-heavy", "--implementation-engine", "claude", "--task-tier", "deep", "--risk", "high", "--allow-high-effort"], "claude", "opus", "high", "task-reviewer-high"),
    ]
    for argv, engine, model, effort, agent in cases:
        r = route(p.parse_args(argv))
        assert r.review_engine == engine, (argv, asdict(r))
        assert r.model == model, (argv, asdict(r))
        assert r.effort == effort, (argv, asdict(r))
        assert r.agent == agent, (argv, asdict(r))
    print("PASS: review-router")


def main() -> int:
    p = parser()
    args = p.parse_args()
    if args.self_test:
        self_test()
        return 0
    result = route(args)
    payload = asdict(result)
    if args.json:
        print(json.dumps(payload, indent=2, ensure_ascii=False))
    else:
        agent = f" agent={result.agent}" if result.agent else ""
        print(f"{result.review_engine}:{result.model} effort={result.effort}{agent} :: {result.rationale}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
