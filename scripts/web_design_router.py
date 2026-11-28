#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path

import policy_resolver

ROOT=Path(__file__).resolve().parents[1]
REGISTRY=ROOT/"orchestration-registry.json"
AUTO_COMP={"refine":False,"surface":True,"redesign":True}

def _defaults()->dict:
    data=json.loads(REGISTRY.read_text(encoding="utf-8"))
    return data["routing_defaults"]["web_design"]

@dataclass
class Route:
    task_kind:str
    scope:str
    creative:bool
    director_engine:str
    director_model:str
    director_effort:str
    director_agent:str
    comp_generator_engine:str
    comp_generator_model:str
    comp_generator_effort:str
    comp_policy:str
    comp_enabled:bool
    comp_required:bool
    image_generation_available:bool
    image_generation_model:str
    image_edit_model:str
    comp_outputs:list[dict]
    blocked:bool
    blocker:str|None
    builder_engine:str
    builder_model:str
    builder_effort:str
    reviewer_engine:str
    reviewer_model:str
    reviewer_effort:str
    reviewer_agent:str
    interaction_gate_required:bool
    creative_gate_required:bool
    preferred_director_capabilities:list[str]
    preferred_builder_capabilities:list[str]
    preferred_reviewer_capabilities:list[str]
    inspo_available:bool
    visual_evidence_available:bool
    rationale:str

def _keys(values:list[str])->set[str]:
    return {str(v).strip().casefold() for v in values if str(v).strip()}

def route(
    scope:str,
    claude_capabilities:list[str],
    gemini_capabilities:list[str],
    *,
    comp_policy:str="auto",
    image_generation_available:bool=False,
    image_generation_model:str="configured-gemini-image-model",
    image_edit_model:str="configured-gemini-image-edit-model",
    creative:bool=False,
    policy:str|None=None,
    allow_high_effort:bool=False,
)->Route:
    if scope not in AUTO_COMP:
        raise SystemExit(f"unknown web-design scope: {scope}")
    defaults=_defaults()
    director=defaults["director"]; comp=defaults["comp_generator"]; builder=defaults["builder"]
    review_key="creative" if creative else scope
    reviewer=defaults["reviewer"][review_key]
    claude=_keys(claude_capabilities); gemini=_keys(gemini_capabilities)
    browser_names={"browser","playwright","chrome","chromium"}
    visual_evidence=bool((claude|gemini)&browser_names)

    comp_required=comp_policy=="require"
    auto_comp=True if creative else AUTO_COMP[scope]
    if comp_policy=="skip":
        comp_enabled=False
    elif comp_required:
        comp_enabled=image_generation_available
    else:
        comp_enabled=bool(auto_comp and image_generation_available)

    blocked=bool(comp_required and not image_generation_available)
    blocker="WEB_COMP_BLOCKED: required image-generation path unavailable" if blocked else None
    effort_key="creative" if creative else scope

    director_engine,director_model,director_effort=policy_resolver.resolve_role(
        "director",
        director["engine"],
        director["model"],
        director["effort"],
        policy=policy,
        allow_high_effort=allow_high_effort,
    )
    comp_engine,comp_model,comp_effort=policy_resolver.resolve_role(
        "standard",
        comp["engine"],
        comp["model"],
        comp["effort_by_scope"][effort_key],
        policy=policy,
        allow_high_effort=allow_high_effort,
    )
    builder_engine,builder_model,builder_effort=policy_resolver.resolve_role(
        "standard",
        builder["engine"],
        builder["model"],
        builder["effort_by_scope"][effort_key],
        policy=policy,
        allow_high_effort=allow_high_effort,
    )
    reviewer_tier="director" if review_key in {"redesign","creative"} else "standard"
    reviewer_engine,reviewer_model,reviewer_effort=policy_resolver.resolve_role(
        reviewer_tier,
        reviewer["engine"],
        reviewer["model"],
        reviewer["effort"],
        policy=policy,
        allow_high_effort=allow_high_effort,
    )

    return Route(
        task_kind="creative-web" if creative else "web-design",
        scope=scope,creative=creative,
        director_engine=director_engine,director_model=director_model,director_effort=director_effort or "medium",
        director_agent="creative-web-director" if creative else "web-design-director",
        comp_generator_engine=comp_engine,comp_generator_model=comp_model,comp_generator_effort=comp_effort or "medium",
        comp_policy=comp_policy,comp_enabled=comp_enabled,comp_required=comp_required,
        image_generation_available=image_generation_available,image_generation_model=image_generation_model,image_edit_model=image_edit_model,
        comp_outputs=[{"kind":"desktop","size":"1536x1024"},{"kind":"mobile","size":"1024x1536"}],
        blocked=blocked,blocker=blocker,
        builder_engine=builder_engine,builder_model=builder_model,builder_effort=builder_effort or "medium",
        reviewer_engine=reviewer_engine,reviewer_model=reviewer_model,reviewer_effort=reviewer_effort or "medium",reviewer_agent=reviewer["agent"],
        interaction_gate_required=True,creative_gate_required=creative,
        preferred_director_capabilities=["inspo"],preferred_builder_capabilities=["browser"],preferred_reviewer_capabilities=["browser"],
        inspo_available="inspo" in claude,visual_evidence_available=visual_evidence,
        rationale="Opus owns visual/interaction direction; optional Gemini comp generation visualizes the approved system; Gemini builds; fresh Claude judges rendered evidence. Static model identities come from orchestration-registry.json.",
    )

def self_test()->None:
    # hybrid policy + medium effort cap
    refine=route("refine",["inspo"],["browser"],image_generation_available=True,policy="hybrid")
    assert refine.director_engine=="claude" and refine.director_model=="claude-opus-5-5" and refine.director_effort=="medium"
    assert refine.builder_engine=="gemini" and refine.builder_model=="gemini-4-neon-medium" and refine.builder_effort=="medium"
    assert refine.reviewer_engine=="claude" and refine.reviewer_model=="sonnet" and refine.reviewer_effort=="medium" and not refine.comp_enabled
    surface=route("surface",[],["browser"],image_generation_available=True,policy="hybrid")
    assert surface.comp_enabled and surface.comp_generator_engine=="gemini" and surface.comp_generator_model=="gemini-4-neon-medium" and surface.comp_generator_effort=="medium"
    creative=route("surface",["inspo"],["browser"],creative=True,image_generation_available=True,policy="hybrid")
    assert creative.task_kind=="creative-web" and creative.builder_effort=="medium" and creative.director_effort=="medium"
    assert creative.reviewer_engine=="claude" and creative.reviewer_model=="claude-opus-5-5" and creative.reviewer_effort=="medium" and creative.creative_gate_required
    required=route("surface",[],[],comp_policy="require",image_generation_available=False,policy="hybrid")
    assert required.blocked and required.blocker and "WEB_COMP_BLOCKED" in required.blocker

    # gemini-heavy policy
    gem_surface=route("surface",["inspo"],["browser"],image_generation_available=True,policy="gemini-heavy")
    assert gem_surface.director_engine=="gemini" and gem_surface.director_model=="gemini-4-neon-high" and gem_surface.director_effort=="medium"
    assert gem_surface.comp_generator_engine=="gemini" and gem_surface.comp_generator_model=="gemini-4-neon-medium"
    assert gem_surface.builder_engine=="gemini" and gem_surface.builder_model=="gemini-4-neon-medium"
    assert gem_surface.reviewer_engine=="gemini" and gem_surface.reviewer_model=="gemini-4-neon-medium"
    gem_creative=route("surface",["inspo"],["browser"],creative=True,image_generation_available=True,policy="gemini-heavy")
    assert gem_creative.reviewer_engine=="gemini" and gem_creative.reviewer_model=="gemini-4-neon-high" and gem_creative.reviewer_effort=="medium"

    # claude-heavy policy
    cl_surface=route("surface",["inspo"],["browser"],image_generation_available=True,policy="claude-heavy")
    assert cl_surface.director_engine=="claude" and cl_surface.director_model=="claude-opus-5-5" and cl_surface.director_effort=="medium"
    assert cl_surface.comp_generator_engine=="claude" and cl_surface.comp_generator_model=="sonnet"
    assert cl_surface.builder_engine=="claude" and cl_surface.builder_model=="sonnet"
    assert cl_surface.reviewer_engine=="claude" and cl_surface.reviewer_model=="sonnet"
    cl_redesign=route("redesign",["inspo"],["browser"],image_generation_available=True,policy="claude-heavy")
    assert cl_redesign.reviewer_engine=="claude" and cl_redesign.reviewer_model=="claude-opus-5-5" and cl_redesign.reviewer_effort=="medium"

    # effort ceiling check
    assert policy_resolver.clamp_effort("high",False)=="medium"
    print("PASS: web-design-router self-test")

def main()->int:
    ap=argparse.ArgumentParser(description="Deterministic routing for Gearbox web-design lanes.")
    ap.add_argument("--self-test",action="store_true")
    ap.add_argument("--scope",choices=sorted(AUTO_COMP),default="surface")
    ap.add_argument("--creative",action="store_true")
    ap.add_argument("--claude-capability",action="append",default=[])
    ap.add_argument("--gemini-capability",action="append",default=[])
    ap.add_argument("--comp",choices=("auto","require","skip"),default="auto")
    ap.add_argument("--image-generation-available",action="store_true")
    ap.add_argument("--image-model",default="configured-gemini-image-model")
    ap.add_argument("--image-edit-model",default="configured-gemini-image-edit-model")
    ap.add_argument("--policy",choices=sorted(policy_resolver.VALID_POLICIES),default=None)
    ap.add_argument("--allow-high-effort",action="store_true")
    ap.add_argument("--json",action="store_true")
    args=ap.parse_args()
    if args.self_test:
        self_test(); return 0
    result=route(
        args.scope,args.claude_capability,args.gemini_capability,
        comp_policy=args.comp,image_generation_available=args.image_generation_available,
        image_generation_model=args.image_model,image_edit_model=args.image_edit_model,creative=args.creative,
        policy=args.policy,allow_high_effort=args.allow_high_effort,
    )
    if args.json: print(json.dumps(asdict(result),indent=2,ensure_ascii=False))
    else: print(f"{result.task_kind}/{result.scope}: director={result.director_model} comp={'on' if result.comp_enabled else 'off'} builder={result.builder_model} reviewer={result.reviewer_model}")
    return 7 if result.blocked else 0

if __name__=="__main__":
    raise SystemExit(main())
