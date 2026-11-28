#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path

import policy_resolver

ROOT=Path(__file__).resolve().parents[1]
REGISTRY=ROOT/"orchestration-registry.json"

@dataclass
class Route:
    task_kind:str
    owner_engine:str
    owner_model:str
    owner_effort:str
    executor_engine:str|None
    executor_model:str|None
    executor_effort:str|None
    reviewer_engine:str|None
    reviewer_model:str|None
    reviewer_effort:str|None
    rationale:str

def _routes()->dict:
    data=json.loads(REGISTRY.read_text(encoding="utf-8"))
    return data["routing_defaults"]["product_quality"]

def _role_tier(model:str)->str:
    if model in {"claude-opus-5-5","gemini-4-neon-high"}:
        return "director"
    if model=="gemini-4-carbon-high":
        return "frontier"
    if model in {"haiku","gemini-4-hydrogen-low"}:
        return "economy"
    return "standard"

def route(task_kind:str,policy:str|None=None,allow_high_effort:bool=False)->Route:
    routes=_routes()
    if task_kind not in routes:
        raise SystemExit(f"unknown product-quality task kind: {task_kind}")
    cfg=routes[task_kind]
    rationale={
        "design-system":"Opus owns system semantics; Gemini applies bounded migrations; fresh Claude reviews drift resolution",
        "a11y-audit":"fresh Claude reviews runtime accessibility; Gemini may repair validated findings",
        "visual-regression":"fresh Claude adjudicates semantic before/after evidence rather than raw pixel distance",
        "content-design":"Claude owns language/state semantics; Gemini may apply bounded copy/resource edits",
        "experience-perf":"Gemini profiles and repairs the measured hot path; fresh Claude adjudicates evidence and trade-offs",
        "art-direction":"Opus owns cross-asset visual coherence; a fresh Claude reviewer checks drift",
        "audio-design":"Opus owns sonic direction; Gemini may execute bounded engine/middleware wiring",
        "level-design":"Opus owns spatial/gameplay direction; Gemini may execute blockout; fresh Opus reviews playtest evidence",
    }[task_kind]

    owner_engine,owner_model,owner_effort=policy_resolver.resolve_role(
        _role_tier(cfg["owner_model"]),
        cfg["owner_engine"],
        cfg["owner_model"],
        cfg["owner_effort"],
        policy=policy,
        allow_high_effort=allow_high_effort,
    )

    executor_engine=cfg.get("executor_engine")
    executor_model=cfg.get("executor_model")
    executor_effort=cfg.get("executor_effort")
    if executor_engine and executor_model:
        executor_engine,executor_model,executor_effort=policy_resolver.resolve_role(
            _role_tier(executor_model),
            executor_engine,
            executor_model,
            executor_effort,
            policy=policy,
            allow_high_effort=allow_high_effort,
        )

    reviewer_engine=cfg.get("reviewer_engine")
    reviewer_model=cfg.get("reviewer_model")
    reviewer_effort=cfg.get("reviewer_effort")
    if reviewer_engine and reviewer_model:
        reviewer_engine,reviewer_model,reviewer_effort=policy_resolver.resolve_role(
            _role_tier(reviewer_model),
            reviewer_engine,
            reviewer_model,
            reviewer_effort,
            policy=policy,
            allow_high_effort=allow_high_effort,
        )

    return Route(
        task_kind=task_kind,
        owner_engine=owner_engine,owner_model=owner_model,owner_effort=owner_effort or "medium",
        executor_engine=executor_engine,executor_model=executor_model,executor_effort=executor_effort,
        reviewer_engine=reviewer_engine,reviewer_model=reviewer_model,reviewer_effort=reviewer_effort,
        rationale=rationale,
    )

def self_test()->None:
    # hybrid + medium effort cap
    ds=route("design-system",policy="hybrid")
    assert ds.owner_engine=="claude" and ds.owner_model=="claude-opus-5-5" and ds.owner_effort=="medium"
    assert ds.executor_engine=="gemini" and ds.executor_model=="gemini-4-neon-medium" and ds.executor_effort=="medium"
    assert ds.reviewer_engine=="claude" and ds.reviewer_model=="sonnet" and ds.reviewer_effort=="medium"
    a11y=route("a11y-audit",policy="hybrid")
    assert a11y.owner_model=="sonnet" and a11y.owner_effort=="medium"
    perf=route("experience-perf",policy="hybrid")
    assert perf.owner_engine=="gemini" and perf.reviewer_model=="sonnet" and perf.owner_effort=="medium"
    level=route("level-design",policy="hybrid")
    assert level.owner_model=="claude-opus-5-5" and level.reviewer_model=="claude-opus-5-5" and level.reviewer_effort=="medium"

    # gemini-heavy
    gem_ds=route("design-system",policy="gemini-heavy")
    assert gem_ds.owner_engine=="gemini" and gem_ds.owner_model=="gemini-4-neon-high" and gem_ds.owner_effort=="medium"
    assert gem_ds.executor_engine=="gemini" and gem_ds.executor_model=="gemini-4-neon-medium"
    assert gem_ds.reviewer_engine=="gemini" and gem_ds.reviewer_model=="gemini-4-neon-medium"
    gem_level=route("level-design",policy="gemini-heavy")
    assert gem_level.owner_model=="gemini-4-neon-high" and gem_level.reviewer_model=="gemini-4-neon-high"

    # claude-heavy
    cl_ds=route("design-system",policy="claude-heavy")
    assert cl_ds.owner_engine=="claude" and cl_ds.owner_model=="claude-opus-5-5" and cl_ds.owner_effort=="medium"
    assert cl_ds.executor_engine=="claude" and cl_ds.executor_model=="sonnet"
    assert cl_ds.reviewer_engine=="claude" and cl_ds.reviewer_model=="sonnet"
    cl_perf=route("experience-perf",policy="claude-heavy")
    assert cl_perf.owner_engine=="claude" and cl_perf.owner_model=="sonnet" and cl_perf.executor_engine=="claude" and cl_perf.executor_model=="sonnet"

    # effort ceiling check
    assert policy_resolver.clamp_effort("high",False)=="medium"
    print("PASS: product-quality-router self-test")

def main()->int:
    ap=argparse.ArgumentParser(description="Deterministic specialist routing for Gearbox product/design quality lanes.")
    ap.add_argument("--self-test",action="store_true")
    ap.add_argument("--task-kind",choices=sorted(_routes()))
    ap.add_argument("--policy",choices=sorted(policy_resolver.VALID_POLICIES),default=None)
    ap.add_argument("--allow-high-effort",action="store_true")
    ap.add_argument("--json",action="store_true")
    args=ap.parse_args()
    if args.self_test:
        self_test(); return 0
    if not args.task_kind:
        ap.error("--task-kind is required")
    result=route(args.task_kind,policy=args.policy,allow_high_effort=args.allow_high_effort)
    if args.json:
        print(json.dumps(asdict(result),indent=2,ensure_ascii=False))
    else:
        print(f"{result.task_kind}: {result.owner_engine}/{result.owner_model} effort={result.owner_effort}")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
