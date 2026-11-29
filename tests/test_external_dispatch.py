"""Exercise the Desktop-facing command with local stand-ins for the vendor CLIs."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import flow
import workers


# Only executable discovery is replaced. The real adapters still build their
# argv, send the brief over stdin, consume events and verify the outcome.
FAKE_AGY = r"""
import json, sys
if sys.argv[1:] == ["models"]:
    print("gemini-pro-orchestrator-neon")
    sys.exit(0)
assert sys.argv[sys.argv.index("--conversation") + 1] == "completed-turn-123"
assert sys.argv[sys.argv.index("--mode") + 1] == "plan"
assert "--sandbox" in sys.argv
request = json.loads(sys.stdin.buffer.read())
assert "哪句会卡住" in request["message"]["content"]
print(json.dumps({"event": "init", "conversation_id": "completed-turn-123",
                  "init": {"model": "gemini-pro-orchestrator-neon"}}))
print(json.dumps({"event": "result", "result": {"status": "SUCCESS",
                  "conversation_id": "completed-turn-123",
                  "structured_output": {"status": "success", "summary": "先说明参数单位。"}}}))
"""

FAKE_CODEX = r"""
import json, pathlib, sys
if sys.argv[1:] == ["login", "status"]:
    print("Logged in using ChatGPT")
    sys.exit(0)
assert sys.argv[1] == "exec"
assert sys.argv[sys.argv.index("--sandbox") + 1] == "workspace-write"
assert "gpt-6.2-sol" in sys.argv
assert "复测说明" in sys.stdin.buffer.read().decode("utf-8")
pathlib.Path("复测.txt").write_text("完成对照", encoding="utf-8")
print(json.dumps({"type": "item.completed", "item": {"type": "agent_message",
                  "text": json.dumps({"status": "success", "summary": "已记录"})}}))
print(json.dumps({"type": "turn.completed"}))
"""


class ExternalDispatchTests(unittest.TestCase):
    def test_default_owners_for_effects_exploration_and_performance(self):
        routes = flow.config()["routes"]
        expected = {
            "claude": ("vfx",),
            "codex": ("implementation", "integration", "perf_analysis", "perf_attribution"),
            "antigravity": ("alternatives", "reader_feedback", "prototype_compare",
                            "tech_validation", "perf_experiment"),
        }
        for agent, names in expected.items():
            for name in names:
                with self.subTest(route=name):
                    self.assertEqual(routes[name]["agent"], agent)

    def test_gemini_followup_returns_to_the_same_conversation(self):
        with tempfile.TemporaryDirectory() as tmp:
            cmd = [sys.executable, "-I", "-X", "utf8", "-c", FAKE_AGY]
            with patch.object(workers, "_command", return_value=cmd):
                report = flow.cli(["run", "reader_feedback", "--workspace", tmp,
                                   "--brief", "哪句会卡住？", "--conversation", "completed-turn-123"])
            self.assertEqual(report["status"], "success", report)
            self.assertEqual(report["summary"], "先说明参数单位。")
            self.assertEqual(report["conversation_id"], "completed-turn-123")
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_codex_writes_only_the_deliverable_in_the_project(self):
        with tempfile.TemporaryDirectory() as tmp:
            brief = Path(tmp, "工作 简报.txt")
            brief.write_text("补一份复测说明", encoding="utf-8")
            cmd = [sys.executable, "-I", "-X", "utf8", "-c", FAKE_CODEX]
            with patch.object(workers, "_command", return_value=cmd):
                report = flow.cli(["run", "implementation", "--workspace", tmp,
                                   "--access", "write", "--brief-file", brief.name, "--output", "复测.txt"])
            self.assertEqual(report["status"], "success", report)
            self.assertEqual(report["outputs"], ["复测.txt"])
            self.assertEqual({p.name for p in Path(tmp).iterdir()}, {brief.name, "复测.txt"})
