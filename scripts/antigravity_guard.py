#!/usr/bin/env python3
"""Antigravity PreToolUse adapter; Claude hook protocol is different."""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import shlex
import sys
import tempfile
from pathlib import Path

FRONT = {"issue", "loop", "flow", "resume", "continue-pr", "autopilot", "reverse"}
ALL_COMMANDS = {
    "setup", "wayfinder", "brainstorm", "shape", "spec-to-issue", "spec-to-issues",
    "issue", "loop", "flow", "plan", "build", "debug", "optimize", "dogfood",
    "asset-image", "pixel-art", "model-3d", "motion-design", "web-design",
    "creative-web", "design-system", "a11y-audit", "visual-regression",
    "content-design", "experience-perf", "seo-audit", "art-direction",
    "audio-design", "level-design", "review-3d", "test-harden", "clean-tests",
    "simplify", "review", "security-audit", "learn", "clean-solutions",
    "skill-doctor", "ship", "retro", "resume", "continue-pr", "reverse", "autopilot",
    "inspect", "video-create",
}
MUTATIONS = {"write_to_file", "replace_file_content", "multi_replace_file_content"}
READ = {"pwd", "ls", "rg", "grep", "head", "tail", "cat", "wc", "stat", "realpath"}
SCRIPTS = {
    "run_state.py", "route_task.py", "gemini_worker.py", "claude_review_worker.py",
    "gemini_claude_router.py", "worktree_manager.py", "issue_preflight.py",
    "evidence.py", "child_jobs.py", "usage_ledger.py",
    "model_router.py", "review_router.py", "final_review_router.py",
    "web_design_router.py", "product_quality_router.py", "game_asset_router.py",
}


def marker(event):
    roots = event.get("workspacePaths") or []
    sid = event.get("conversationId")
    if not isinstance(roots, list) or not roots or not isinstance(roots[0], str) or not isinstance(sid, str) or not sid:
        return None
    digest = hashlib.sha256((str(Path(roots[0]).resolve()) + "\n" + sid).encode()).hexdigest()
    return Path(tempfile.gettempdir()) / "gearbox-antigravity" / (digest + ".json")


def parse_front_door(event) -> tuple[bool, str | None]:
    prompt = event.get("lastUserInput", "")
    if not isinstance(prompt, str):
        return False, None
    match = re.match(r"^\s*/(gearbox[:./-])?([a-z][a-z0-9-]+)\b", prompt)
    if not match:
        return False, None
    return bool(match.group(1)), match.group(2)


def front_door(event):
    _, cmd = parse_front_door(event)
    return cmd


def shell_allowed(command):
    if not isinstance(command, str) or not command.strip():
        return False
    if any(c in command for c in ("\n", "\r", ";", "|", "<", ">", chr(96))) or "&&" in command or "$(" in command:
        return False
    try:
        argv = shlex.split(command)
    except ValueError:
        return False
    if not argv:
        return False
    exe = Path(argv[0]).name
    if exe in READ:
        return True
    if exe == "git":
        offset = 3 if len(argv) > 3 and argv[1] == "-C" else 1
        return len(argv) > offset and argv[offset] in {"status", "diff", "show", "log", "rev-parse", "ls-files", "merge-base", "cat-file", "diff-tree", "check-ignore"}
    if exe in {"python", "python3"} and len(argv) > 1:
        return "/scripts/" in argv[1].replace("\\", "/") and Path(argv[1]).name in SCRIPTS
    return False


def read_active_command(path):
    if not path or not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return True
    if isinstance(data, dict) and isinstance(data.get("command"), str) and data["command"]:
        return data["command"]
    return True


def evaluate(event, active):
    if not active:
        return {"decision": "allow", "reason": "No active Gearbox guarded run"}
    call = event.get("toolCall") or {}
    name = call.get("name")
    args = call.get("args") or {}
    if name == "invoke_subagent":
        return {
            "decision": "deny",
            "reason": "invoke_subagent is forbidden during Gearbox runs; only Gearbox routers may select models (use gemini_worker.py or claude_review_worker.py)",
        }
    is_front = (active is True) or (isinstance(active, str) and active in FRONT)
    if is_front:
        if name in MUTATIONS:
            return {"decision": "deny", "reason": "Delegate product edits to a worker"}
        if name == "run_command" and (not isinstance(args, dict) or not shell_allowed(args.get("CommandLine", ""))):
            return {"decision": "deny", "reason": "Orchestrator shell command is not approved"}
    return {"decision": "allow", "reason": "Allowed by Gearbox"}


def run(mode, event):
    path = marker(event)
    if mode == "activate":
        prefixed, cmd = parse_front_door(event)
        if path and cmd in ALL_COMMANDS and (prefixed or cmd in FRONT):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"command": cmd}), encoding="utf-8")
        return {}
    if mode == "deactivate":
        if path:
            path.unlink(missing_ok=True)
        return {}
    if mode == "check":
        return evaluate(event, read_active_command(path))
    raise ValueError("invalid mode")


def self_test():
    event = {"conversationId": "s", "workspacePaths": ["/tmp/project"], "lastUserInput": "/gearbox:issue 7"}
    assert front_door(event) == "issue"
    assert parse_front_door(event) == (True, "issue")
    assert parse_front_door({"lastUserInput": "/issue 7"}) == (False, "issue")
    assert parse_front_door({"lastUserInput": "/plan"}) == (False, "plan")
    assert front_door({"lastUserInput": "/gearbox:a11y-audit src"}) == "a11y-audit"
    assert front_door({"lastUserInput": "/gearbox:model-3d hero"}) == "model-3d"
    assert shell_allowed("git status")
    assert shell_allowed("python3 /plugin/scripts/gemini_worker.py --self-test")
    assert shell_allowed("python3 /plugin/scripts/model_router.py --json")
    assert shell_allowed("python3 /plugin/scripts/review_router.py --json")
    for command in ("git add .", "rm -rf .", "python3 foo.py", "git status && touch a"):
        assert not shell_allowed(command)
    event["toolCall"] = {"name": "write_to_file", "args": {"TargetFile": "src/x"}}
    assert evaluate(event, True)["decision"] == "deny"
    assert evaluate(event, "issue")["decision"] == "deny"
    assert evaluate(event, "brainstorm")["decision"] == "allow"
    assert evaluate(event, False)["decision"] == "allow"
    event["toolCall"] = {"name": "run_command", "args": {"CommandLine": "rm -rf src"}}
    assert evaluate(event, True)["decision"] == "deny"
    assert evaluate(event, "issue")["decision"] == "deny"
    assert evaluate(event, "brainstorm")["decision"] == "allow"

    # invoke_subagent denied during any Gearbox command regardless of Model arg
    subagent_cases = [
        {"Model": "inherit", "TypeName": "research"},
        {"Model": "flash_lite", "TypeName": "research"},
        {"Model": "flash", "TypeName": "research"},
        {"Model": "pro", "TypeName": "self"},
        {"TypeName": "research"},
    ]
    for cmd in ("brainstorm", "issue", "plan", "inspect", "video-create"):
        test_event = {
            "conversationId": f"self-test-{cmd}",
            "workspacePaths": ["/tmp/gearbox-self-test"],
            "lastUserInput": f"/gearbox:{cmd} test",
        }
        try:
            run("activate", test_event)
            for sub_args in subagent_cases:
                test_event["toolCall"] = {"name": "invoke_subagent", "args": sub_args}
                res = run("check", test_event)
                assert res["decision"] == "deny", (cmd, sub_args, res)
            test_event["toolCall"] = {"name": "write_to_file", "args": {"TargetFile": "src/x"}}
            write_res = run("check", test_event)
            expected = "deny" if cmd in FRONT else "allow"
            assert write_res["decision"] == expected, (cmd, write_res)
        finally:
            run("deactivate", test_event)

    # Unprefixed built-in Antigravity commands (/plan, /learn) do NOT activate the guard
    for builtin_cmd in ("plan", "learn"):
        builtin_event = {
            "conversationId": f"self-test-unprefixed-{builtin_cmd}",
            "workspacePaths": ["/tmp/gearbox-self-test"],
            "lastUserInput": f"/{builtin_cmd} something",
            "toolCall": {"name": "invoke_subagent", "args": {"Model": "flash_lite", "TypeName": "research"}},
        }
        try:
            run("deactivate", builtin_event)
            run("activate", builtin_event)
            res = run("check", builtin_event)
            assert res["decision"] == "allow", (builtin_cmd, res)
        finally:
            run("deactivate", builtin_event)

    # Unprefixed FRONT commands (/issue 7) still activate the guard
    unprefixed_front = {
        "conversationId": "self-test-unprefixed-issue",
        "workspacePaths": ["/tmp/gearbox-self-test"],
        "lastUserInput": "/issue 7",
        "toolCall": {"name": "invoke_subagent", "args": {"Model": "flash_lite", "TypeName": "research"}},
    }
    try:
        run("activate", unprefixed_front)
        assert run("check", unprefixed_front)["decision"] == "deny"
    finally:
        run("deactivate", unprefixed_front)

    # Corrupt/malformed marker JSON fails closed (denies invoke_subagent)
    corrupt_event = {
        "conversationId": "self-test-corrupt-marker",
        "workspacePaths": ["/tmp/gearbox-self-test"],
        "toolCall": {"name": "invoke_subagent", "args": {"Model": "flash_lite", "TypeName": "research"}},
    }
    corrupt_path = marker(corrupt_event)
    assert corrupt_path is not None
    try:
        corrupt_path.parent.mkdir(parents=True, exist_ok=True)
        corrupt_path.write_text("{not valid json", encoding="utf-8")
        assert run("check", corrupt_event)["decision"] == "deny"
    finally:
        run("deactivate", corrupt_event)

    # invoke_subagent allowed when no Gearbox command is active
    inactive_event = {
        "conversationId": "self-test-inactive",
        "workspacePaths": ["/tmp/gearbox-self-test"],
        "toolCall": {"name": "invoke_subagent", "args": {"Model": "flash", "TypeName": "research"}},
    }
    run("deactivate", inactive_event)
    assert run("check", inactive_event)["decision"] == "allow"
    assert evaluate(inactive_event, False)["decision"] == "allow"
    print("PASS: antigravity guard self-test")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("mode", choices=["activate", "check", "deactivate", "self-test"])
    mode = p.parse_args().mode
    if mode == "self-test":
        self_test()
        return
    try:
        event = json.load(sys.stdin)
        output = run(mode, event if isinstance(event, dict) else {})
    except (ValueError, OSError, json.JSONDecodeError):
        output = {"decision": "deny", "reason": "Malformed hook input"} if mode == "check" else {}
    print(json.dumps(output))

if __name__ == "__main__":
    main()
