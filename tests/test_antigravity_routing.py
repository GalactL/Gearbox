import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import antigravity_guard
import claude_review_worker
import gemini_claude_router
import gemini_worker
import model_router
import review_router
import route_task


class AntigravityRoutingTests(unittest.TestCase):
    def test_gemini_claude_router_selects_model_and_effort_by_task(self):
        docs = gemini_claude_router.route("docs", risk="low")
        self.assertEqual(docs["model"], "gemini-4-hydrogen-low")
        self.assertEqual(docs["effort"], "low")
        self.assertIsNone(docs["review_provider"])

        feat = gemini_claude_router.route("feature", risk="medium")
        self.assertEqual(feat["model"], "gemini-4-neon-medium")
        self.assertEqual(feat["effort"], "medium")
        self.assertEqual(feat["review_provider"], "claude")
        self.assertEqual(feat["review_cli_model"], "sonnet")

        sec = gemini_claude_router.route("security", risk="high")
        self.assertEqual(sec["model"], "gemini-4-neon-high")
        self.assertEqual(sec["effort"], "high")
        self.assertEqual(sec["review_cli_model"], "sonnet")

        arch = gemini_claude_router.route("architecture", risk="critical")
        self.assertEqual(arch["model"], "gemini-4-carbon-high")
        self.assertEqual(arch["effort"], "high")
        self.assertEqual(arch["review_model"], "claude-opus-5-5")
        self.assertEqual(arch["review_cli_model"], "opus")

    def test_claude_review_worker_resolves_aliases(self):
        self.assertEqual(claude_review_worker.resolve_model("claude-opus-5-5"), "opus")
        self.assertEqual(claude_review_worker.resolve_model("claude-opus-5-5-high"), "opus")
        self.assertEqual(claude_review_worker.resolve_model("claude-sonnet-5-5"), "sonnet")
        self.assertEqual(claude_review_worker.resolve_model("sonnet"), "sonnet")

    def test_gemini_worker_command_includes_effort(self):
        cmd = gemini_worker.command("agy", "do task", "gemini-4-neon-high", Path("schema.json"), "auto", effort="high")
        self.assertIn("--effort", cmd)
        self.assertIn("high", cmd)

    def test_model_router_gemini_claude_provider_set(self):
        p = model_router.parser()
        docs = model_router.route(p.parse_args(["--task-kind", "docs", "--provider-set", "gemini-claude"]))
        self.assertEqual(docs.model, "gemini-4-hydrogen-low")
        feat = model_router.route(p.parse_args(["--task-kind", "feature", "--provider-set", "gemini-claude"]))
        self.assertEqual(feat.model, "gemini-4-neon-medium")
        mig = model_router.route(p.parse_args(["--task-kind", "migration", "--risk", "high", "--breadth", "broad", "--verification", "weak", "--provider-set", "gemini-claude"]))
        self.assertEqual(mig.model, "gemini-4-neon-high")
        dbg = model_router.route(p.parse_args(["--task-kind", "debug", "--risk", "high", "--ambiguity", "high", "--breadth", "broad", "--verification", "weak", "--failed-attempts", "2", "--provider-set", "gemini-claude"]))
        self.assertEqual(dbg.model, "gemini-4-carbon-high")

    def test_review_router_gemini_claude_cross_provider(self):
        p = review_router.parser()
        r1 = review_router.route(p.parse_args(["--implementation-engine", "gemini", "--task-tier", "deep", "--risk", "high"]))
        self.assertEqual(r1.review_engine, "claude")
        self.assertEqual(r1.model, "opus")
        r2 = review_router.route(p.parse_args(["--implementation-engine", "claude", "--task-tier", "normal", "--provider-set", "gemini-claude"]))
        self.assertEqual(r2.review_engine, "gemini")
        self.assertEqual(r2.model, "gemini-4-neon-medium")

    def test_route_task_antigravity_translates_codex_to_gemini(self):
        web = route_task.route_task("web-design", [], ["browser"], antigravity=True)["route"]
        self.assertEqual(web["builder_engine"], "gemini")
        self.assertEqual(web["builder_model"], "gemini-4-neon-medium")
        self.assertEqual(web["director_engine"], "claude")
        m3d = route_task.route_task("model-3d", [], ["blender"], antigravity=True)["route"]
        self.assertEqual(m3d["delegate_engine"], "gemini")
        self.assertEqual(m3d["delegate_model"], "gemini-4-carbon-high")

    def test_gemini_claude_router_policies(self):
        gh = gemini_claude_router.route("feature", risk="medium", policy="gemini-heavy")
        self.assertEqual(gh["model_policy"], "gemini-heavy")
        self.assertEqual(gh["provider"], "gemini")
        self.assertEqual(gh["model"], "gemini-4-neon-medium")
        self.assertEqual(gh["review_provider"], "claude")

        ch = gemini_claude_router.route("feature", risk="medium", policy="claude-heavy")
        self.assertEqual(ch["model_policy"], "claude-heavy")
        self.assertEqual(ch["provider"], "claude")
        self.assertEqual(ch["cli_model"], "sonnet")
        self.assertEqual(ch["review_provider"], "gemini")

    def test_antigravity_guard_allows_windows_python_and_routers(self):
        self.assertTrue(antigravity_guard.shell_allowed("py scripts/model_router.py --self-test"))
        self.assertTrue(antigravity_guard.shell_allowed("python3 /plugin/scripts/review_router.py --self-test"))

    def test_antigravity_guard_allows_rtk_commands(self):
        self.assertTrue(antigravity_guard.shell_allowed("rtk git status"))
        self.assertTrue(antigravity_guard.shell_allowed("rtk.exe git push"))
        self.assertTrue(antigravity_guard.shell_allowed("rtk gain"))
        self.assertFalse(antigravity_guard.shell_allowed("rtk git status && touch a"))


if __name__ == "__main__":
    unittest.main()
