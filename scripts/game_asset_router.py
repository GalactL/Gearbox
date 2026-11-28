#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from dataclasses import asdict, dataclass
from pathlib import Path

import policy_resolver

ROOT=Path(__file__).resolve().parents[1]
REGISTRY=ROOT/"orchestration-registry.json"
THREE_D_CAPABILITIES=("blender","godot")
MOTION_CAPABILITIES=("blender","godot","aseprite")

def _routes()->dict:
    data=json.loads(REGISTRY.read_text(encoding="utf-8"))
    return data["routing_defaults"]["game_asset"]

@dataclass
class Route:
    task_kind:str
    forced:bool
    engine:str
    model:str
    effort:str
    mode:str
    required_capabilities:list[str]
    preferred_capabilities:list[str]
    blocked:bool
    blocker:str|None
    review_engine:str|None
    review_model:str|None
    delegate_engine:str|None
    delegate_model:str|None
    delegate_effort:str|None
    delegate_required_capabilities:list[str]
    delegation_available:bool
    delegation_required:bool
    delegation_policy:str|None
    rationale:str

def _available(values:list[str])->dict[str,str]:
    return {str(value).casefold():str(value) for value in values if str(value).strip()}

def _pick(available:dict[str,str],names:tuple[str,...])->str|None:
    for name in names:
        if name in available:
            return available[name]
    return None

def _role_tier(model:str)->str:
    if model=="gemini-4-carbon-high":
        return "frontier"
    if model=="claude-opus-5-5":
        return "director"
    if model=="gemini-4-neon-high":
        return "deep"
    if model in {"haiku","gemini-4-hydrogen-low"}:
        return "economy"
    return "standard"

def route(
    task_kind:str,
    claude_capabilities:list[str],
    gemini_capabilities:list[str],
    three_d:bool=False,
    policy:str|None=None,
    allow_high_effort:bool=False,
)->Route:
    routes=_routes()
    if task_kind not in routes:
        raise SystemExit(f"unknown game-asset task kind: {task_kind}")
    base=routes[task_kind]
    claude=_available(claude_capabilities); gemini=_available(gemini_capabilities)
    required=[]; delegate_required=[]; preferred=[]; blocked=False; blocker=None
    mode="direct-model"; delegation_available=False; delegation_required=False; delegation_policy=None

    if task_kind=="pixel-art":
        preferred=["aseprite"]
        if "aseprite" in gemini:
            required=[gemini["aseprite"]]; mode="aseprite-mcp"
        else:
            mode="direct-sol-generation"
    elif task_kind=="model-3d":
        preferred=list(THREE_D_CAPABILITIES)
        gemini_tool=_pick(gemini,THREE_D_CAPABILITIES)
        delegation_policy="Gemini Carbon/high produces substantive 3D assets with Blender/Godot. A fresh independent Gemini session reviews the exported artifact."
        delegation_available=gemini_tool is not None
        delegation_required=False
        if gemini_tool:
            required=[gemini_tool]
            mode="gemini-carbon-3d-execution"
        else:
            blocked=True; blocker="3D production requires Blender or Godot available to Gemini Carbon; Claude-only tools cannot satisfy the forced execution route"; mode="capability-blocked"
    elif task_kind=="motion-design":
        preferred=list(MOTION_CAPABILITIES)
        claude_tool=_pick(claude,MOTION_CAPABILITIES); gemini_tool=_pick(gemini,MOTION_CAPABILITIES)
        delegation_available=gemini_tool is not None
        if three_d:
            preferred=list(THREE_D_CAPABILITIES)
            gemini_tool=_pick(gemini,THREE_D_CAPABILITIES)
            delegation_policy="3D motion production uses Gemini GPT-6.2 Carbon/high and an independent Carbon review; Opus directs."
            delegation_required=True
            delegation_available=gemini_tool is not None
            if gemini_tool:
                delegate_required=[gemini_tool]; mode="opus-directed-astra-3d-motion"
            else:
                blocked=True; blocker="3D motion requires Blender or Godot available to Gemini Carbon"; mode="capability-blocked"
        else:
            delegation_policy="Opus 5.5 directs non-3D motion; Gemini GPT-6.2 Neon may execute bounded animation/tool operations."
            if claude_tool:
                required=[claude_tool]; mode="opus-motion-direct-with-gemini-delegation" if gemini_tool else "opus-motion-direct"
                if gemini_tool: delegate_required=[gemini_tool]
            elif gemini_tool:
                mode="opus-directed-gemini-motion-execution"; delegation_required=True; delegate_required=[gemini_tool]
            else:
                blocked=True; blocker="motion execution requires Blender, Godot or Aseprite on Claude or Gemini"; mode="capability-blocked"
    elif task_kind=="review-3d":
        preferred=list(THREE_D_CAPABILITIES)
        gemini_tool=_pick(gemini,THREE_D_CAPABILITIES)
        if gemini_tool:
            required=[gemini_tool]; mode=f"{gemini_tool.casefold()}-review"
        else:
            blocked=True; blocker="3D Carbon review requires Blender or Godot available to Gemini"; mode="capability-blocked"
    elif task_kind=="video-create":
        preferred=["fal-video"]
        tool=_pick(claude,("fal-video",)) or _pick(gemini,("fal-video",))
        if tool:
            required=[tool]; mode="image-first-fal-model-selection"
        else:
            blocked=True; blocker="Video requires FAL_KEY and fal-client on an available execution worker"; mode="capability-blocked"
    elif task_kind=="asset-image":
        mode="direct-sol-generation"

    rationale={
        "video-create":"Opus video producer chooses the cheapest capable fal image-to-video model after image dependency and spend approval",
        "asset-image":"game image generation is pinned to Gemini GPT-6.2 Neon",
        "pixel-art":"pixel art is pinned to Gemini GPT-6.2 Neon; Aseprite MCP is preferred when available",
        "model-3d":"Gemini Carbon/high owns substantive 3D production; fresh independent Gemini Carbon review is mandatory",
        "motion-design":"Opus 5.5 directs motion; Gemini Carbon/high executes 3D motion, while non-3D motion may use Neon",
        "review-3d":"3D asset review is pinned to Gemini GPT-6.2 Carbon with a live 3D inspection capability",
    }[task_kind]

    owner_cap="gemini" if task_kind in {"model-3d","review-3d"} else None
    engine,model,effort=policy_resolver.resolve_role(
        _role_tier(base["model"]),
        base["engine"],
        base["model"],
        base["effort"],
        policy=policy,
        allow_high_effort=allow_high_effort,
        capability_engine=owner_cap,
    )

    review_engine=base.get("review_engine")
    review_model=base.get("review_model")
    if review_engine and review_model:
        review_cap="gemini" if task_kind=="model-3d" else None
        review_engine,review_model,_=policy_resolver.resolve_role(
            _role_tier(review_model),
            review_engine,
            review_model,
            "medium",
            policy=policy,
            allow_high_effort=allow_high_effort,
            capability_engine=review_cap,
        )

    delegate_engine=base.get("delegate_engine")
    delegate_model="gemini-4-carbon-high" if task_kind=="motion-design" and three_d else base.get("delegate_model")
    delegate_effort=base.get("delegate_effort")
    if delegate_engine and delegate_model:
        delegate_cap="gemini" if (task_kind=="motion-design" and three_d) else None
        delegate_engine,delegate_model,delegate_effort=policy_resolver.resolve_role(
            _role_tier(delegate_model),
            delegate_engine,
            delegate_model,
            delegate_effort,
            policy=policy,
            allow_high_effort=allow_high_effort,
            capability_engine=delegate_cap,
        )

    return Route(
        task_kind=task_kind,forced=True,engine=engine,model=model,effort=effort or "medium",mode=mode,
        required_capabilities=required,preferred_capabilities=preferred,blocked=blocked,blocker=blocker,
        review_engine=review_engine,review_model=review_model,
        delegate_engine=delegate_engine,delegate_model=delegate_model,delegate_effort=delegate_effort,
        delegate_required_capabilities=delegate_required,delegation_available=delegation_available,
        delegation_required=delegation_required,delegation_policy=delegation_policy,rationale=rationale,
    )

def self_test()->None:
    # hybrid + medium effort cap
    image=route("asset-image",[],[],policy="hybrid")
    assert image.engine=="gemini" and image.model=="gemini-4-neon-medium" and image.effort=="medium" and not image.blocked
    pixel=route("pixel-art",[],["aseprite","godot"],policy="hybrid")
    assert pixel.required_capabilities==["aseprite"] and pixel.mode=="aseprite-mcp" and pixel.effort=="medium"
    direct=route("model-3d",["blender"],["blender"],policy="hybrid")
    assert direct.engine=="gemini" and direct.model=="gemini-4-carbon-high" and direct.effort=="medium" and direct.delegate_model is None and direct.review_model=="gemini-4-carbon-high"
    delegated=route("model-3d",[],["blender"],policy="hybrid")
    assert delegated.mode=="gemini-carbon-3d-execution" and not delegated.delegation_required and delegated.required_capabilities==["blender"]
    assert route("model-3d",[],[],policy="hybrid").blocked
    assert route("model-3d",["blender"],[],policy="hybrid").blocked
    motion=route("motion-design",["godot"],["blender"],policy="hybrid")
    assert motion.engine=="claude" and motion.model=="claude-opus-5-5" and motion.effort=="medium"
    assert motion.delegate_engine=="gemini" and motion.delegate_model=="gemini-4-neon-high" and motion.delegate_effort=="medium" and motion.delegation_available
    motion3d=route("motion-design",["godot"],["blender"],three_d=True,policy="hybrid")
    assert motion3d.delegate_engine=="gemini" and motion3d.delegate_model=="gemini-4-carbon-high" and motion3d.delegation_required and motion3d.delegate_required_capabilities==["blender"]
    assert route("motion-design",["godot"],[],three_d=True,policy="hybrid").blocked
    review=route("review-3d",["blender"],["godot"],policy="hybrid")
    assert review.engine=="gemini" and review.model=="gemini-4-carbon-high" and review.effort=="medium" and review.required_capabilities==["godot"]

    # gemini-heavy
    gem_motion=route("motion-design",["godot"],["blender"],policy="gemini-heavy")
    assert gem_motion.engine=="gemini" and gem_motion.model=="gemini-4-neon-high" and gem_motion.effort=="medium"
    assert gem_motion.delegate_engine=="gemini" and gem_motion.delegate_model=="gemini-4-neon-high" and gem_motion.delegate_effort=="medium"
    gem_video=route("video-create",["fal-video"],[],policy="gemini-heavy")
    assert gem_video.engine=="gemini" and gem_video.model=="gemini-4-neon-high" and gem_video.effort=="medium"
    assert gem_video.delegate_engine=="gemini" and gem_video.delegate_model=="gemini-4-neon-medium"

    # claude-heavy (with hard 3D capability locks on Gemini)
    cl_image=route("asset-image",[],[],policy="claude-heavy")
    assert cl_image.engine=="claude" and cl_image.model=="sonnet" and cl_image.effort=="medium"
    cl_motion=route("motion-design",["godot"],["blender"],policy="claude-heavy")
    assert cl_motion.engine=="claude" and cl_motion.model=="claude-opus-5-5" and cl_motion.delegate_engine=="claude" and cl_motion.delegate_model=="claude-opus-5-5"
    cl_motion3d=route("motion-design",["godot"],["blender"],three_d=True,policy="claude-heavy")
    assert cl_motion3d.engine=="claude" and cl_motion3d.model=="claude-opus-5-5"
    assert cl_motion3d.delegate_engine=="gemini" and cl_motion3d.delegate_model=="gemini-4-carbon-high"
    cl_3d=route("model-3d",["blender"],["blender"],policy="claude-heavy")
    assert cl_3d.engine=="gemini" and cl_3d.model=="gemini-4-carbon-high" and cl_3d.review_engine=="gemini" and cl_3d.review_model=="gemini-4-carbon-high"
    cl_rev3d=route("review-3d",["blender"],["godot"],policy="claude-heavy")
    assert cl_rev3d.engine=="gemini" and cl_rev3d.model=="gemini-4-carbon-high"

    # effort ceiling check
    assert policy_resolver.clamp_effort("high",False)=="medium"
    print("PASS: game-asset-router self-test")

def main()->int:
    ap=argparse.ArgumentParser(description="Deterministic specialist routing for Gearbox game assets and motion.")
    ap.add_argument("--self-test",action="store_true")
    ap.add_argument("--three-d",action="store_true",help="Force Carbon/Gemini 3D motion execution; only applies to motion-design")
    ap.add_argument("--task-kind",choices=sorted(_routes()))
    ap.add_argument("--available-capability",action="append",default=[])
    ap.add_argument("--claude-capability",action="append",default=[])
    ap.add_argument("--gemini-capability",action="append",default=[])
    ap.add_argument("--policy",choices=sorted(policy_resolver.VALID_POLICIES),default=None)
    ap.add_argument("--allow-high-effort",action="store_true")
    ap.add_argument("--json",action="store_true")
    args=ap.parse_args()
    if args.self_test:
        self_test(); return 0
    if not args.task_kind: ap.error("--task-kind is required")
    if args.three_d and args.task_kind!="motion-design": ap.error("--three-d is only valid for motion-design")
    shared=args.available_capability
    result=route(
        args.task_kind,[*shared,*args.claude_capability],[*shared,*args.gemini_capability],
        three_d=args.three_d,policy=args.policy,allow_high_effort=args.allow_high_effort,
    )
    if args.json: print(json.dumps(asdict(result),indent=2,ensure_ascii=False))
    else: print(f"{result.task_kind}: {result.engine}/{result.model} effort={result.effort} mode={result.mode}")
    return 7 if result.blocked else 0

if __name__=="__main__":
    raise SystemExit(main())
