---
name: model-3d
description: "Create game-ready 3D assets with route resolution via scripts/game_asset_router.py per model_policy and hard 3D capabilities (Blender/Godot on Gemini). The resolved director owns art direction/topology decisions; substantive modeling/tool execution is delegated to Gemini with live Blender/Godot capability."
argument-hint: "[brief/spec/scope] [--apply]"
---

# Model game-ready 3D assets

Read `references/game-asset-contract.md` and `references/model-3d-workflow.md`. Read `references/art-direction.md` when an art-direction contract or style bible exists; inherit it explicitly and record intentional deviations.

Resolve the route with `scripts/game_asset_router.py --task-kind model-3d`, passing Claude and Gemini capabilities separately. The router resolves the director, executor, and reviewer per `.gearbox/config.md` `model_policy` (or `--policy`) and hard 3D capabilities (Blender/Godot on Gemini), keeping `effort <= medium` by default (escalating above `medium` only for extremely complex tasks with explicit user authorization). Never hardcode fixed provider overrides or `inherit` outside the router output.

Substantive 3D modeling—including Blender/Godot operations, topology, UVs, rigging, and export—MUST execute on Gemini with a live Gemini Blender/Godot capability, even if Claude also has one. This hard capability lock does not transfer art direction or final acceptance away from the policy-resolved director. Separately scoped trivial metadata/rename work may use a cheaper policy-allowed Gemini tier.

Actual modeling requires Blender or Godot on Gemini. If Gemini cannot access a credible 3D tool surface, return `GAME_ASSET_ROUTE_BLOCKED`, even if Claude can.

The task packet must pin engine target, scale/unit convention, source/export format, poly/triangle budget, texture/material budget, pivot/origin, UV expectations, collision/LOD/rigging needs, naming and destination paths.

Use the router-resolved director as creative/technical owner (for example `model-3d-opus` when `model_policy` selects Claude, or the policy-resolved Gemini director in `gemini-heavy`). The Gemini 3D executor handles all substantive geometry, exact-dimension blockout, topology/rig work, UV/material operations, collision/LOD generation, export/bake and tool work. The director inspects delegated artifacts before acceptance.

Every completed `model-3d` artifact MUST pass a fresh independent specialized `review-3d` gate (resolved by `scripts/game_asset_router.py --task-kind review-3d` with Blender/Godot on Gemini) before being asset-ready. That review supplements normal code review when the task also changes runtime code.
