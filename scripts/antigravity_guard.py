#!/usr/bin/env python3
"""Antigravity PreToolUse adapter; Claude hook protocol is different."""
from __future__ import annotations
import argparse
import hashlib
import io
import json
import re
import shlex
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

FRONT = {"issue", "loop", "flow", "resume", "continue-pr", "autopilot", "reverse"}
MUTATIONS = {"write_to_file", "replace_file_content", "multi_replace_file_content"}
READ = {"pwd", "ls", "rg", "grep", "head", "tail", "cat", "wc", "stat", "realpath"}
READONLY_SUBAGENTS = {"research", "gearbox-inspector"}
SCRIPTS = {"run_state.py", "route_task.py", "gemini_worker.py", "claude_review_worker.py", "gemini_claude_router.py", "worktree_manager.py", "issue_preflight.py", "evidence.py", "child_jobs.py", "usage_ledger.py"}


def marker(event):
    roots = event.get("workspacePaths") or []
    sid = event.get("conversationId")
    if not isinstance(roots, list) or not roots or not isinstance(roots[0], str) or not isinstance(sid, str) or not sid:
        return None
    digest = hashlib.sha256((str(Path(roots[0]).resolve()) + "\n" + sid).encode()).hexdigest()
    return Path(tempfile.gettempdir()) / "gearbox-antigravity" / (digest + ".json")


def front_door(event):
    prompt = event.get("lastUserInput", "")
    if not isinstance(prompt, str):
        return None
    match = re.match(r"^\s*/(?:gearbox[:./-])?([a-z][a-z-]+)\b", prompt)
    return match.group(1) if match else None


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


def evaluate(event, active):
    if not active:
        return {"decision": "allow", "reason": "No active Gearbox guarded run"}
    if not isinstance(event, dict):
        return {"decision": "deny", "reason": "Malformed hook input"}
    call = event.get("toolCall")
    if not isinstance(call, dict) or not isinstance(call.get("name"), str):
        return {"decision": "deny", "reason": "Malformed toolCall"}
    name = call["name"]
    args = call.get("args", {})
    if name in MUTATIONS:
        return {"decision": "deny", "reason": "Delegate product edits to a worker"}
    if name == "run_command" and (not isinstance(args, dict) or not shell_allowed(args.get("CommandLine", ""))):
        return {"decision": "deny", "reason": "Orchestrator shell command is not approved"}
    if name == "invoke_subagent":
        if not isinstance(args, dict):
            return {"decision": "deny", "reason": "Malformed invoke_subagent arguments"}
        model = args.get("Model")
        type_name = args.get("TypeName")
        workspace = args.get("Workspace")
        if not isinstance(model, str) or not model.strip() or model.strip().lower() == "inherit":
            return {"decision": "deny", "reason": "invoke_subagent requires an explicit non-inherit Model"}
        if not isinstance(type_name, str) or type_name not in READONLY_SUBAGENTS:
            return {
                "decision": "deny",
                "reason": "invoke_subagent is restricted to read-only agents (research, gearbox-inspector); use gemini_worker.py or claude_review_worker.py",
            }
        if workspace is not None and workspace != "inherit":
            return {
                "decision": "deny",
                "reason": "invoke_subagent must use Workspace='inherit'; isolated workers must use gemini_worker.py",
            }
    return {"decision": "allow", "reason": "Allowed by Gearbox"}


def run(mode, event):
    path = marker(event)
    if mode == "activate":
        if path and front_door(event) in FRONT:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps({"command": front_door(event)}), encoding="utf-8")
        return {}
    if mode == "deactivate":
        if path:
            path.unlink(missing_ok=True)
        return {}
    if mode == "check":
        return evaluate(event, bool(path and path.exists()))
    raise ValueError("invalid mode")


def self_test():
    event = {"conversationId": "s", "workspacePaths": ["/tmp/project"], "lastUserInput": "/gearbox:issue 7"}
    assert front_door(event) == "issue"
    assert shell_allowed("git status")
    assert shell_allowed("python3 /plugin/scripts/gemini_worker.py --self-test")
    for command in ("git add .", "rm -rf .", "python3 foo.py", "git status && touch a"):
        assert not shell_allowed(command)
    event["toolCall"] = {"name": "write_to_file", "args": {"TargetFile": "src/x"}}
    assert evaluate(event, True)["decision"] == "deny"
    assert evaluate(event, False)["decision"] == "allow"
    event["toolCall"] = {"name": "run_command", "args": {"CommandLine": "rm -rf src"}}
    assert evaluate(event, True)["decision"] == "deny"
    event["toolCall"] = {"name": "invoke_subagent", "args": "invalid"}
    assert evaluate(event, True)["decision"] == "deny"
    for bad_model in ("inherit", "INHERIT", "Inherit", "", "   "):
        event["toolCall"] = {"name": "invoke_subagent", "args": {"TypeName": "research", "Model": bad_model}}
        res = evaluate(event, True)
        assert res["decision"] == "deny" and res["reason"] == "invoke_subagent requires an explicit non-inherit Model"
    event["toolCall"] = {"name": "invoke_subagent", "args": {"TypeName": "research"}}
    res = evaluate(event, True)
    assert res["decision"] == "deny" and res["reason"] == "invoke_subagent requires an explicit non-inherit Model"
    for bad_type in ("self", ["research"], {"name": "research"}):
        event["toolCall"] = {"name": "invoke_subagent", "args": {"TypeName": bad_type, "Model": "flash"}}
        res = evaluate(event, True)
        assert res["decision"] == "deny" and "read-only agents" in res["reason"]
    for ro_type, bad_ws in (("research", "branch"), ("research", "share"), ("gearbox-inspector", "branch")):
        event["toolCall"] = {"name": "invoke_subagent", "args": {"TypeName": ro_type, "Model": "flash", "Workspace": bad_ws}}
        res = evaluate(event, True)
        assert res["decision"] == "deny" and "Workspace='inherit'" in res["reason"]
    event["toolCall"] = {"name": "invoke_subagent", "args": {"TypeName": "self", "Model": "inherit", "Workspace": "branch"}}
    assert evaluate(event, False)["decision"] == "allow"
    event["toolCall"] = {"name": "invoke_subagent", "args": {"TypeName": "research", "Model": "flash"}}
    assert evaluate(event, True)["decision"] == "allow"
    event["toolCall"] = {"name": "invoke_subagent", "args": {"TypeName": "research", "Model": "flash", "Workspace": "inherit"}}
    assert evaluate(event, True)["decision"] == "allow"
    event["toolCall"] = {"name": "invoke_subagent", "args": {"TypeName": "gearbox-inspector", "Model": "flash_lite"}}
    assert evaluate(event, True)["decision"] == "allow"
    for raw_in in ("{invalid", '["not-a-dict"]'):
        with patch.object(sys, "argv", ["antigravity_guard.py", "check"]), patch.object(sys, "stdin", io.StringIO(raw_in)), patch.object(sys, "stdout", new_callable=io.StringIO) as out:
            main()
            assert json.loads(out.getvalue())["decision"] == "deny"
    with patch.object(sys, "argv", ["antigravity_guard.py", "check"]), patch.object(sys, "stdin", io.StringIO("{}")), patch.object(sys.modules[__name__], "run", side_effect=TypeError("boom")), patch.object(sys, "stdout", new_callable=io.StringIO) as out:
        main()
        assert json.loads(out.getvalue())["decision"] == "deny"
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
        if not isinstance(event, dict):
            raise ValueError("Hook event must be a JSON object")
        output = run(mode, event)
    except Exception:
        output = {"decision": "deny", "reason": "Malformed hook input"} if mode == "check" else {}
    print(json.dumps(output))

if __name__ == "__main__":
    main()
