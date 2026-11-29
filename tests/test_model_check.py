import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import workers


class ModelCheckTests(unittest.TestCase):
    def check(self, adapter, entries, levels, catalog):
        agent = {"adapter": adapter, "models": entries}
        with patch.object(workers, "_command", return_value=[adapter]), \
             patch.object(workers, "_login"), \
             patch.object(workers, "_probe", side_effect=[("v1", ""), (catalog, "")]):
            return workers.check_worker(adapter, agent, levels, Path.cwd())

    def test_codex_reports_live_levels_and_default_beyond_allowed_subset(self):
        catalog = json.dumps({"models": [
            {"slug": "sol", "supported_reasoning_levels": [{"effort": "low"}, {"effort": "max"}],
             "default_reasoning_level": "low"},
            {"slug": "astra", "supported_reasoning_levels": [{"effort": "high"}]}
        ]})
        result = self.check("codex", {"sol": {"levels": ["max"], "default": "max"}, "astra": ["high"]},
                            {"sol": ["max"], "astra": ["high"]}, catalog)
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["models"], {"sol": ["max"], "astra": ["high"]})
        self.assertEqual(result["model_catalog"]["sol"], {"levels": ["low", "max"], "default": "low",
                                                          "default_source": "cli"})
        self.assertIsNone(result["model_catalog"]["astra"]["default"])

    def test_agy_resolves_picker_entries_and_labels_config_default(self):
        catalog = "\n".join([
            "gemini-4-neon-low\tGemini 4 Neon (Low)",
            "gemini-4-neon-xhigh\tGemini 4 Neon (XHigh)",
            "gemini-pro-orchestrator-neon\tOrchestrator (Neon)",
            "gemini-pro-orchestrator\tOrchestrator (Carbon)",
        ])
        entries = {
            "gemini-4-neon": {"levels": ["low", "high"], "default": "low"},
            "gemini-pro-orchestrator": {"levels": ["default"], "default": "default"},
            "gemini-pro-orchestrator-neon": ["default"],
            "gemini-4-carbon": {"levels": ["medium"], "default": "medium"},
        }
        allowed = {name: value["levels"] if isinstance(value, dict) else value for name, value in entries.items()}
        result = self.check("antigravity", entries, allowed, catalog)
        self.assertEqual(result["status"], "attention")
        self.assertEqual(result["missing_models"], {"gemini-4-neon": ["high"], "gemini-4-carbon": ["medium"]})
        self.assertEqual(result["models"]["gemini-4-neon"], ["low"])
        models = result["model_catalog"]
        self.assertEqual(models["gemini-4-neon"], {"levels": ["low", "xhigh"], "default": "low",
                                                  "default_source": "config"})
        self.assertEqual(models["gemini-pro-orchestrator"], {"levels": ["default"], "default": "default",
                                                            "default_source": "config"})
        self.assertIsNone(models["gemini-pro-orchestrator-neon"]["default"])
        self.assertEqual(models["gemini-4-carbon"], {"levels": [], "default": None, "default_source": None})


class WorkerTurnTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.workspace = Path(temporary.name)
        self.task = {"brief": '中文 "\n $() & |', "outputs": [], "refs": [], "access": "read", "kind": "text"}
        self.receipt = {"status": "success", "summary": "实测结果"}

    def run_turn(self, adapter, events, *, exit_code=0, stderr=""):
        # Real child process and pipes. This helper never launches a model.
        driver = self.workspace / "fake cli.py"
        driver.write_text(
            "import json, sys\nfrom pathlib import Path\n"
            "Path('argv.json').write_text(json.dumps(sys.argv[1:]), encoding='utf-8')\n"
            "Path('stdin.txt').write_bytes(sys.stdin.buffer.read())\n"
            f"for event in {events!r}: print(json.dumps(event))\n"
            f"print({stderr!r}, file=sys.stderr)\nsys.exit({exit_code!r})\n", encoding="utf-8")
        with patch.object(workers, "_command", return_value=[sys.executable, str(driver)]), \
             patch.object(workers, "_login"), \
             patch.object(workers, "_agy_catalog", return_value={"neon-high": "neon-high"}):
            return workers.run_worker(adapter, {"adapter": adapter}, "neon", "high", self.task, self.workspace)

    def test_codex_receipt_requires_successful_process_and_completed_turn(self):
        message = {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(self.receipt)}}
        end = {"type": "turn.completed"}
        self.assertEqual(self.run_turn("codex", [message, end]), self.receipt)
        args = json.loads((self.workspace / "argv.json").read_text())
        self.assertEqual(args[args.index("--sandbox") + 1], "read-only")
        self.assertIn('forced_login_method="chatgpt"', args)
        self.assertEqual(args[-1], "-")
        self.assertNotIn(self.task["brief"], args)
        self.assertIn(json.dumps(self.task["brief"], ensure_ascii=False),
                      (self.workspace / "stdin.txt").read_text(encoding="utf-8"))
        self.assertEqual(self.run_turn("codex", [message])["status"], "failed")
        failure = {"type": "turn.failed", "error": {"message": "quota exhausted"}}
        result = self.run_turn("codex", [message, failure], exit_code=1)
        self.assertEqual(result["status"], "failed")
        self.assertIn("quota exhausted", result["summary"])
        self.assertEqual(self.run_turn("codex", [message, end], exit_code=2)["status"], "failed")
        error = {"type": "error", "message": "connection lost"}
        self.assertIn("connection lost", self.run_turn("codex", [error])["summary"])
        self.assertEqual(self.run_turn("codex", [error, message, end]), self.receipt)

    def test_agy_pins_model_and_resumes_only_selected_conversation(self):
        result = {"conversation_id": "abc-123", "status": "SUCCESS", "structured_output": self.receipt}
        events = [{"event": "init", "conversation_id": "abc-123", "init": {"model": "neon-high"}},
                  {"event": "result", "result": result}]
        for resume in (False, True):
            if resume:
                self.task["conversation"] = "abc-123"
            report = self.run_turn("antigravity", events)
            self.assertEqual(report["status"], "success")
            self.assertEqual(report["conversation_id"], "abc-123")
            args = json.loads((self.workspace / "argv.json").read_text())
            self.assertEqual(args[args.index("--model") + 1], "neon-high")
            self.assertIn("--sandbox", args)
            self.assertEqual(args[args.index("--mode") + 1], "plan")
            self.assertNotIn("--continue", args)
            self.assertEqual("--conversation" in args, resume)
            if resume:
                self.assertEqual(args[args.index("--conversation") + 1], "abc-123")
            records = (self.workspace / "stdin.txt").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(records), 1)
            self.assertEqual(json.loads(records[0])["event"], "user")
        self.task["conversation"] = "unrelated-id"
        self.assertEqual(self.run_turn("antigravity", events)["status"], "failed")
        self.assertEqual(self.run_turn("codex", [])["status"], "failed")

    def test_agy_rejects_duplicate_terminal_and_permission_denial(self):
        end = {"event": "result", "result": {"status": "SUCCESS", "structured_output": self.receipt}}
        denied = {"event": "step_update", "step_update": {"state": "DENIED", "tool_name": "write"}}
        for events in ([end, end], [denied, end],
                       [{"event": "init", "init": {"model": "different"}}, end]):
            self.assertEqual(self.run_turn("antigravity", events)["status"], "failed")
        self.assertEqual(self.run_turn("antigravity", [end], stderr="Access denied")["status"], "failed")
        for reason in ("print_timeout", "interrupted", "error"):
            end["result"]["finished_reason"] = reason
            report = self.run_turn("antigravity", [end])
            self.assertEqual(report["status"], "failed")
            self.assertIn(reason, report["summary"])

    def test_native_task_output_exposes_only_tool_activity(self):
        private = {"command": "echo private-argument"}
        codex_tool = {"type": "item.started", "item": {"type": "command_execution", **private}}
        agy_tool = {"event": "step_update", "step_update": {"step_type": "tool", "step_index": 4,
                    "tool_name": "run_command", "tool_info": {"parameters": private}}}
        activity = io.StringIO()
        with redirect_stderr(activity):
            self.run_turn("codex", [codex_tool])
            self.run_turn("antigravity", [agy_tool, agy_tool])
        self.assertIn("执行命令", activity.getvalue())
        self.assertEqual(activity.getvalue().count("run_command"), 1)
        self.assertNotIn("private-argument", activity.getvalue())

    def test_image_proof_uses_only_current_thread_originals(self):
        self.task.update(kind="image", access="write", outputs=["asset.png"])
        (self.workspace / "asset.png").write_bytes(b"raster fixture")
        home = self.workspace / "home"
        for thread in ("other", "current"):
            directory = home / "generated_images" / thread
            directory.mkdir(parents=True)
            (directory / "original.png").write_bytes(b"raster fixture" if thread == "other" else b"other bytes")
        with patch.dict(os.environ, {"CODEX_HOME": str(home)}):
            for native, expected in ((False, "artifact_and_worker_report_only"), (True, "native_tool_event")):
                self.assertEqual(workers._image_proof(self.workspace, self.task, "current", native)
                                 ["image_provenance"], expected)
            (directory / "original.png").write_bytes(b"raster fixture")
            evidence = workers._image_proof(self.workspace, self.task, "current", False)
            self.assertEqual(evidence["image_provenance"], "current_thread_original")
            self.assertEqual(evidence["matching_native_originals"], ["asset.png"])


if __name__ == "__main__":
    unittest.main()
