#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from dataclasses import asdict, is_dataclass
from pathlib import Path

import game_asset_router
import policy_resolver
import product_quality_router
import web_design_router

ROOT=Path(__file__).resolve().parents[1]
REGISTRY_PATH=ROOT/"orchestration-registry.json"

def load_registry()->dict:
    data=json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))
    if data.get("schema_version")!=1:
        raise SystemExit("unsupported orchestration registry schema")
    return data

def route_task(
    task_kind:str,
    claude_capabilities:list[str],
    gemini_capabilities:list[str],
    *,
    scope:str="surface",
    comp_policy:str="auto",
    image_generation_available:bool=False,
    image_model:str="configured-gemini-image-model",
    image_edit_model:str="configured-gemini-image-edit-model",
    policy:str|None=None,
    allow_high_effort:bool=False,
):
    registry=load_registry()
    entry=registry.get("task_routes",{}).get(task_kind)
    if not entry:
        raise SystemExit(f"no specialist route registered for task kind: {task_kind}")
    router=entry["router"]
    if router=="game_asset":
        result=game_asset_router.route(
            task_kind,
            claude_capabilities,
            gemini_capabilities,
            policy=policy,
            allow_high_effort=allow_high_effort,
        )
    elif router=="web_design":
        result=web_design_router.route(
            scope,
            claude_capabilities,
            gemini_capabilities,
            comp_policy=comp_policy,
            image_generation_available=image_generation_available,
            image_generation_model=image_model,
            image_edit_model=image_edit_model,
            creative=bool(entry.get("creative",False)),
            policy=policy,
            allow_high_effort=allow_high_effort,
        )
    elif router=="product_quality":
        result=product_quality_router.route(
            task_kind,
            policy=policy,
            allow_high_effort=allow_high_effort,
        )
    else:
        raise SystemExit(f"unknown router backend: {router}")
    payload=asdict(result) if is_dataclass(result) else dict(result)
    return {
        "schema_version":1,
        "task_kind":task_kind,
        "router_backend":router,
        "route":payload,
    }

def self_test()->None:
    r=route_task("model-3d",["blender"],["blender"],policy="hybrid")
    assert r["router_backend"]=="game_asset" and r["route"]["model"]=="gemini-4-carbon-high" and r["route"]["effort"]=="medium"
    r=route_task("creative-web",["inspo"],["browser"],image_generation_available=True,policy="hybrid")
    assert r["router_backend"]=="web_design" and r["route"]["creative"] is True and r["route"]["director_effort"]=="medium"
    r=route_task("video-create",["fal-video"],[],policy="hybrid")
    assert r["route"]["mode"]=="image-first-fal-model-selection" and not r["route"]["blocked"]
    assert route_task("video-create",[],[],policy="hybrid")["route"]["blocked"]
    r=route_task("a11y-audit",[],[],policy="hybrid")
    assert r["router_backend"]=="product_quality" and r["route"]["owner_model"]=="sonnet" and r["route"]["owner_effort"]=="medium"

    # gemini-heavy forwarding
    g_web=route_task("creative-web",["inspo"],["browser"],image_generation_available=True,policy="gemini-heavy")
    assert g_web["route"]["director_engine"]=="gemini" and g_web["route"]["director_model"]=="gemini-4-neon-high"
    assert g_web["route"]["reviewer_engine"]=="gemini" and g_web["route"]["reviewer_model"]=="gemini-4-neon-high"
    g_pq=route_task("a11y-audit",[],[],policy="gemini-heavy")
    assert g_pq["route"]["owner_engine"]=="gemini" and g_pq["route"]["owner_model"]=="gemini-4-neon-medium"
    g_ga=route_task("video-create",["fal-video"],[],policy="gemini-heavy")
    assert g_ga["route"]["engine"]=="gemini" and g_ga["route"]["model"]=="gemini-4-neon-high"

    # claude-heavy forwarding
    c_web=route_task("web-design",["inspo"],["browser"],image_generation_available=True,policy="claude-heavy")
    assert c_web["route"]["director_engine"]=="claude" and c_web["route"]["builder_engine"]=="claude" and c_web["route"]["builder_model"]=="sonnet"
    c_pq=route_task("experience-perf",[],[],policy="claude-heavy")
    assert c_pq["route"]["owner_engine"]=="claude" and c_pq["route"]["owner_model"]=="sonnet"
    c_3d=route_task("model-3d",["blender"],["blender"],policy="claude-heavy")
    assert c_3d["route"]["engine"]=="gemini" and c_3d["route"]["model"]=="gemini-4-carbon-high"
    print("PASS: unified route-task self-test")

def main()->int:
    ap=argparse.ArgumentParser(description="Unified specialist routing facade for Gearbox.")
    ap.add_argument("--self-test",action="store_true")
    ap.add_argument("--task-kind")
    ap.add_argument("--scope",choices=("refine","surface","redesign"),default="surface")
    ap.add_argument("--claude-capability",action="append",default=[])
    ap.add_argument("--gemini-capability",action="append",default=[])
    ap.add_argument("--comp",choices=("auto","require","skip"),default="auto")
    ap.add_argument("--image-generation-available",action="store_true")
    ap.add_argument("--image-model",default="configured-gemini-image-model")
    ap.add_argument("--image-edit-model",default="configured-gemini-image-edit-model")
    ap.add_argument("--policy",choices=sorted(policy_resolver.VALID_POLICIES),default=None)
    ap.add_argument("--allow-high-effort",action="store_true")
    args=ap.parse_args()
    if args.self_test:
        self_test(); return 0
    if not args.task_kind:
        ap.error("--task-kind is required")
    payload=route_task(
        args.task_kind,args.claude_capability,args.gemini_capability,
        scope=args.scope,
        comp_policy=args.comp,
        image_generation_available=args.image_generation_available,
        image_model=args.image_model,
        image_edit_model=args.image_edit_model,
        policy=args.policy,
        allow_high_effort=args.allow_high_effort,
    )
    print(json.dumps(payload,indent=2,ensure_ascii=False))
    blocked=bool(payload["route"].get("blocked",False))
    return 7 if blocked else 0

if __name__=="__main__":
    raise SystemExit(main())
