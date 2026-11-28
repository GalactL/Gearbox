#!/usr/bin/env python3
"""Execute one Antigravity headless worker in a dedicated, clean Git worktree."""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMAS = {
    "implementation": ROOT / "references/worker-implementation-result.schema.json",
    "review": ROOT / "references/worker-review-result.schema.json",
    "director": ROOT / "references/worker-review-result.schema.json",
}
REQUIRED = {
    "implementation": {"status", "summary", "integration_base_sha", "head_sha",
                       "changed_files", "verification", "risks", "notes"},
    "review": {"status", "summary", "findings", "verification_gaps", "residual_risks"},
    "director": {"status", "summary", "findings", "verification_gaps", "residual_risks"},
}
READ_ONLY_KINDS = {"review", "director"}
MODEL_ID_RE = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
MODEL_HEADER_WORDS = {"model", "models", "id", "name", "fetching", "available"}


def fail(message):
    print("gemini-worker: " + message, file=sys.stderr)
    raise SystemExit(7)


def git(repo, *args):
    proc = subprocess.run(["git", "-C", str(repo), *args], text=True, capture_output=True)
    if proc.returncode:
        fail("git failed: " + proc.stderr.strip())
    return proc.stdout.rstrip("\r\n")


def command(bin_name, prompt, model, schema, mode, effort=None):
    if not model or not model.strip():
        fail("Explicit model ID required (verify with agy models)")
    cmd = [bin_name, "-p", prompt, "--model", model, "--mode", mode,
           "--output-format", "json", "--json-schema", str(schema)]
    if mode == "auto":
        cmd.append("--sandbox")
    if effort:
        cmd += ["--effort", effort]
    return cmd


def parse_response(raw, kind):
    try:
        envelope = json.loads(raw)
    except json.JSONDecodeError:
        fail("Antigravity did not return JSON")
    if not isinstance(envelope, dict) or envelope.get("status") != "SUCCESS":
        fail("Antigravity returned unsuccessful result")
    payload = envelope.get("structured_output")
    if not isinstance(payload, dict) or not REQUIRED[kind] <= payload.keys():
        fail("Missing structured result fields")
    return envelope, payload


def parse_porcelain_paths(porcelain: str) -> list[str]:
    return sorted({
        line[3:].split(" -> ")[-1]
        for line in porcelain.splitlines()
        if len(line) > 3
    })


def changed_paths(repo, base):
    names = set(git(repo, "diff", "--name-only", base, "HEAD").splitlines())
    porcelain = git(repo, "status", "--porcelain", "--untracked-files=all")
    names.update(parse_porcelain_paths(porcelain))
    return sorted(p for p in names if p)


def outside_ownership(paths, owned):
    return [p for p in paths if not any(
        p == root.rstrip("/") or p.startswith(root.rstrip("/") + "/") for root in owned)]


def parse_models_output(raw: str) -> set[str]:
    models: set[str] = set()
    for line in raw.splitlines():
        stripped = line.strip()
        if not stripped or stripped.endswith("..."):
            continue
        token = stripped.split()[0]
        if token.lower() in MODEL_HEADER_WORDS:
            continue
        if MODEL_ID_RE.match(token):
            models.add(token)
    return models


def available_models(agy_bin: str = "agy") -> set[str]:
    try:
        proc = subprocess.run([agy_bin, "models"], capture_output=True, text=True)
    except OSError:
        return set()
    if proc.returncode != 0:
        return set()
    return parse_models_output(proc.stdout)


def validate_model(model: str, models: set[str]) -> None:
    if not models:
        fail("Could not determine available models from agy models")
    if model not in models:
        fail(f"Model {model!r} not found in agy models")


def check_ownership_requirement(kind: str, owned_paths: list[str]) -> None:
    if kind == "implementation" and not owned_paths:
        fail("Explicit owned paths required")


def check_post_run_paths(kind: str, paths: list[str], owned_paths: list[str]) -> None:
    if kind in READ_ONLY_KINDS and paths:
        fail(f"{kind.capitalize()} attempted to mutate the worktree")
    violating = outside_ownership(paths, owned_paths) if kind == "implementation" else []
    if violating:
        fail("Ownership violations: " + ", ".join(violating))


def verify_meta_model(meta_path: Path, expected_model: str) -> None:
    if not expected_model or not expected_model.strip():
        fail("Expected model must be non-empty")
    meta_path = Path(meta_path)
    if not meta_path.is_file():
        fail(f"Missing worker metadata: {meta_path}")
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"Invalid worker metadata {meta_path}: {exc}")
    actual = data.get("model") if isinstance(data, dict) else None
    if not isinstance(actual, str) or not actual.strip():
        fail(f"Worker metadata {meta_path} missing non-empty model")
    if actual != expected_model:
        fail(f"Worker metadata model mismatch: expected {expected_model!r}, got {actual!r}")


def self_test():
    c = command("agy", "test", "gemini-4-neon-medium", Path("/tmp/schema.json"), "auto")
    assert c[:3] == ["agy", "-p", "test"] and "--json-schema" in c and "--sandbox" in c
    assert "--effort" in command("agy", "test", "gemini", Path("/tmp/s.json"), "plan", "high")
    payload = {k: [] for k in REQUIRED["review"]}
    assert parse_response(json.dumps({"status":"SUCCESS","structured_output":payload}), "review")[1] == payload
    assert "director" in SCHEMAS and "director" in REQUIRED and "director" in READ_ONLY_KINDS
    assert parse_response(json.dumps({"status":"SUCCESS","structured_output":payload}), "director")[1] == payload
    try:
        parse_response(json.dumps({"status":"ERROR"}), "review")
    except SystemExit:
        pass
    else:
        raise AssertionError("Accepted failed execution")
    assert outside_ownership(["src/a.py", "docs/readme.md"], ["src"]) == ["docs/readme.md"]
    assert parse_porcelain_paths(" M references/control-plane.md\n?? docs/new.md\n") == [
        "docs/new.md",
        "references/control-plane.md",
    ]

    sample_models = (
        "Fetching available models...\n"
        "gemini-4-neon-medium\tGemini 4 Neon (Medium)\n"
        "gemini-4-carbon-high\tGemini 4 Carbon (High)\n"
        "claude-opus-5-5-medium\tClaude Opus 5.5 (Medium)\n"
    )
    parsed = parse_models_output(sample_models)
    assert parsed == {"gemini-4-neon-medium", "gemini-4-carbon-high", "claude-opus-5-5-medium"}, parsed
    validate_model("gemini-4-neon-medium", parsed)
    for bad_model, model_set, label in [
        ("any-model", set(), "empty available models"),
        ("nonexistent-model", parsed, "unknown model"),
    ]:
        try:
            validate_model(bad_model, model_set)
        except SystemExit:
            pass
        else:
            raise AssertionError(f"Accepted {label}")

    check_ownership_requirement("director", [])
    check_ownership_requirement("review", [])
    check_ownership_requirement("implementation", ["src"])
    try:
        check_ownership_requirement("implementation", [])
    except SystemExit:
        pass
    else:
        raise AssertionError("Accepted implementation without owned paths")

    check_post_run_paths("director", [], [])
    check_post_run_paths("implementation", ["src/a.py"], ["src"])
    for kind, paths, owned, label in [
        ("director", ["src/a.py"], [], "director worktree mutation"),
        ("review", ["src/a.py"], [], "review worktree mutation"),
        ("implementation", ["docs/readme.md"], ["src"], "ownership violation"),
    ]:
        try:
            check_post_run_paths(kind, paths, owned)
        except SystemExit:
            pass
        else:
            raise AssertionError(f"Accepted {label}")

    with tempfile.TemporaryDirectory() as tmp:
        meta = Path(tmp) / "worker.meta.json"
        meta.write_text(json.dumps({"model": "gemini-4-neon-medium", "kind": "director"}), encoding="utf-8")
        verify_meta_model(meta, "gemini-4-neon-medium")
        for bad_target, expected in [
            (Path(tmp) / "missing.meta.json", "gemini-4-neon-medium"),
            (meta, "gemini-4-carbon-high"),
            (meta, ""),
        ]:
            try:
                verify_meta_model(bad_target, expected)
            except SystemExit:
                pass
            else:
                raise AssertionError(f"Expected verify_meta_model failure for {bad_target}")
        meta.write_text(json.dumps({"model": ""}), encoding="utf-8")
        try:
            verify_meta_model(meta, "gemini-4-neon-medium")
        except SystemExit:
            pass
        else:
            raise AssertionError("Accepted empty model in meta.json")
        meta.write_text("{not-json", encoding="utf-8")
        try:
            verify_meta_model(meta, "gemini-4-neon-medium")
        except SystemExit:
            pass
        else:
            raise AssertionError("Accepted invalid JSON in meta.json")

    print("PASS: gemini-worker self-test")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--worktree", type=Path)
    ap.add_argument("--prompt", type=Path)
    ap.add_argument("--result", type=Path)
    ap.add_argument("--meta", type=Path)
    ap.add_argument("--kind", choices=tuple(REQUIRED), default="implementation")
    ap.add_argument("--model")
    ap.add_argument("--effort", choices=["low","medium","high","xhigh","max"])
    ap.add_argument("--agy-bin", default="agy")
    ap.add_argument("--owned-path", action="append", default=[])
    ap.add_argument("--required-capability", action="append", default=[])
    ap.add_argument("--skip-model-check", action="store_true")
    ap.add_argument("--verify-meta", type=Path)
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        self_test()
        return
    if args.verify_meta:
        if not args.model:
            ap.error("--model is required with --verify-meta")
        verify_meta_model(args.verify_meta, args.model)
        return
    if not all([args.worktree, args.prompt, args.result, args.model]):
        ap.error("worktree, prompt, result and model are required")
    repo = args.worktree.resolve()
    if not repo.is_dir() or not args.prompt.is_file():
        fail("Missing worktree/prompt")
    if not shutil.which(args.agy_bin):
        fail("Antigravity CLI missing or not authenticated")
    check_ownership_requirement(args.kind, args.owned_path)
    if args.required_capability:
        fail("MCP capability preflight not yet implemented for Antigravity workers")
    if not args.skip_model_check:
        validate_model(args.model, available_models(args.agy_bin))
    base = git(repo, "rev-parse", "HEAD")
    if git(repo, "status", "--porcelain"):
        fail("Worker worktree must be clean before execution")
    schema = SCHEMAS[args.kind]
    prompt = args.prompt.read_text(encoding="utf-8")
    mode = "plan" if args.kind in READ_ONLY_KINDS else "auto"
    cmd = command(args.agy_bin, prompt, args.model, schema, mode, args.effort)
    started = time.time()
    proc = subprocess.run(cmd, cwd=repo, capture_output=True, text=True)
    if proc.returncode:
        fail("Antigravity exited " + str(proc.returncode) + ": " + proc.stderr[-800:])
    envelope, payload = parse_response(proc.stdout, args.kind)
    paths = changed_paths(repo, base)
    check_post_run_paths(args.kind, paths, args.owned_path)
    args.result.parent.mkdir(parents=True, exist_ok=True)
    args.result.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    metadata = args.meta or args.result.with_suffix(".meta.json")
    metadata.parent.mkdir(parents=True, exist_ok=True)
    metadata.write_text(json.dumps({
        "provider":"gemini", "kind":args.kind, "model":args.model, "effort":args.effort, "mode":mode, "base_sha":base,
        "prompt_sha256":hashlib.sha256(prompt.encode()).hexdigest(),
        "result_sha256":hashlib.sha256(args.result.read_bytes()).hexdigest(),
        "usage":envelope.get("usage", {}), "duration_seconds":round(time.time()-started, 3),
        "changed_paths":paths, "review_isolation":"plan-mode-plus-clean-tree-gate" if args.kind in READ_ONLY_KINDS else "not-applicable",
    }, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
