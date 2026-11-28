#!/usr/bin/env python3
"""Offline Antigravity manifest and hooks contract smoke checks."""
import argparse
import ast
import json
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_guard_commands(guard_path: Path):
    tree = ast.parse(guard_path.read_text(encoding="utf-8"), filename=str(guard_path))
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "ALL_COMMANDS":
                    value = ast.literal_eval(node.value)
                    if isinstance(value, (set, list, tuple, frozenset)):
                        return set(value)
    return None


def validate(root):
    errors = []
    p = root / ".antigravity-plugin" / "plugin.json"
    hooks = root / "hooks.json"
    try:
        manifest = json.loads(p.read_text(encoding="utf-8"))
        hook_groups = json.loads(hooks.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return [str(exc)]
    if manifest.get("name") != "gearbox":
        errors.append("Antigravity plugin name must be gearbox")
    if manifest.get("$schema") != "https://antigravity.google/schemas/v1/plugin.json":
        errors.append("Unexpected Antigravity schema")
    for name, group in hook_groups.items():
        if not isinstance(group, dict):
            errors.append("Invalid hook group: " + name)
            continue
        for event in ("PreInvocation", "Stop"):
            if not isinstance(group.get(event), list):
                errors.append("Missing flat hook list: " + event)
        if not isinstance(group.get("PreToolUse"), list):
            errors.append("Missing PreToolUse matcher list")
        has_invoke_subagent = False
        for item in group.get("PreToolUse", []):
            if "matcher" not in item or not isinstance(item.get("hooks"), list):
                errors.append("Missing matcher/hooks in PreToolUse")
            elif isinstance(item.get("matcher"), str) and "invoke_subagent" in item["matcher"].split("|"):
                has_invoke_subagent = True
        if not has_invoke_subagent:
            errors.append(f"PreToolUse matcher in {name} must cover invoke_subagent")
    for path in ("GEMINI.md", "rules/AGENTS.md", "scripts/gemini_worker.py",
                 "scripts/gemini_claude_router.py", "scripts/antigravity_guard.py"):
        if not (root / path).is_file():
            errors.append("Missing native component: " + path)
    agents_dir = root / "agents"
    if agents_dir.is_dir():
        for agent_file in sorted(agents_dir.glob("*.md")):
            text = agent_file.read_text(encoding="utf-8")
            if "model: inherit" in text:
                errors.append(f"Disallowed model: inherit in {agent_file.relative_to(root).as_posix()}")
            if "subagent: true" in text:
                errors.append(f"Disallowed subagent: true in {agent_file.relative_to(root).as_posix()}")
    skills_dir = root / "skills"
    guard_path = root / "scripts" / "antigravity_guard.py"
    if skills_dir.is_dir() and guard_path.is_file():
        try:
            guard_commands = _load_guard_commands(guard_path)
        except (OSError, SyntaxError, ValueError) as exc:
            errors.append(f"Failed to parse ALL_COMMANDS in scripts/antigravity_guard.py: {exc}")
        else:
            if guard_commands is None:
                errors.append("Missing ALL_COMMANDS in scripts/antigravity_guard.py")
            else:
                missing_skills = sorted(
                    d.name for d in skills_dir.iterdir()
                    if d.is_dir() and d.name not in guard_commands
                )
                if missing_skills:
                    errors.append(
                        "Skills missing from ALL_COMMANDS in scripts/antigravity_guard.py: "
                        + ", ".join(missing_skills)
                    )
    return errors


def _write_fixture(root: Path):
    (root / ".antigravity-plugin").mkdir(parents=True)
    (root / ".antigravity-plugin" / "plugin.json").write_text(
        json.dumps({"name": "gearbox", "$schema": "https://antigravity.google/schemas/v1/plugin.json"}),
        encoding="utf-8",
    )
    (root / "hooks.json").write_text(
        json.dumps({
            "gearbox-control-plane": {
                "PreInvocation": [],
                "Stop": [],
                "PreToolUse": [{"matcher": "write_to_file|invoke_subagent", "hooks": []}],
            }
        }),
        encoding="utf-8",
    )
    for rel in ("GEMINI.md", "rules/AGENTS.md", "scripts/gemini_worker.py", "scripts/gemini_claude_router.py"):
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text("# stub\n", encoding="utf-8")
    (root / "scripts" / "antigravity_guard.py").write_text(
        'ALL_COMMANDS = {"issue"}\n', encoding="utf-8"
    )
    (root / "skills" / "issue").mkdir(parents=True)
    (root / "agents").mkdir(parents=True)
    (root / "agents" / "gearbox-orchestrator.md").write_text(
        "---\nname: gearbox-orchestrator\nmodel: pro\nsubagent: false\n---\n",
        encoding="utf-8",
    )


def self_test():
    assert validate(ROOT) == [], validate(ROOT)

    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        _write_fixture(tmp)
        assert validate(tmp) == [], validate(tmp)

        # Negative: missing invoke_subagent in hooks.json PreToolUse matcher
        hooks_path = tmp / "hooks.json"
        orig_hooks = hooks_path.read_text(encoding="utf-8")
        hooks_path.write_text(
            json.dumps({
                "gearbox-control-plane": {
                    "PreInvocation": [],
                    "Stop": [],
                    "PreToolUse": [{"matcher": "write_to_file|run_command", "hooks": []}],
                }
            }),
            encoding="utf-8",
        )
        errs = validate(tmp)
        assert any("invoke_subagent" in e for e in errs), errs
        hooks_path.write_text(orig_hooks, encoding="utf-8")

        # Negative: agents/*.md containing subagent: true
        bad_agent = tmp / "agents" / "bad-agent.md"
        bad_agent.write_text("---\nname: bad\nmodel: pro\nsubagent: true\n---\n", encoding="utf-8")
        errs = validate(tmp)
        assert any("subagent: true" in e for e in errs), errs
        bad_agent.unlink()

        # Negative: skill directory missing from ALL_COMMANDS
        extra_skill = tmp / "skills" / "unregistered-skill"
        extra_skill.mkdir()
        errs = validate(tmp)
        assert any("ALL_COMMANDS" in e and "unregistered-skill" in e for e in errs), errs

    print("PASS: Antigravity static manifest validation")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--self-test", action="store_true")
    args = p.parse_args()
    if args.self_test:
        self_test()
        return
    issues = validate(ROOT)
    for issue in issues:
        print("ERROR: " + issue)
    if issues:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
