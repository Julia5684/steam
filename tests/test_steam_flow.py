import hashlib
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zlib


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import flow
import workers


def png_bytes():
    def chunk(kind, payload):
        return struct.pack(">I", len(payload)) + kind + payload + struct.pack(">I", zlib.crc32(kind + payload))

    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(b"\x00\x1a\x57\x81")) + chunk(b"IEND", b""))


class DirectRunTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.workspace = Path(self.temp.name).resolve() / "project"
        self.workspace.mkdir()
        worker_patch = patch.object(workers, "run_worker")
        self.worker = worker_patch.start()
        self.addCleanup(worker_patch.stop)
        self.worker.return_value = {"status": "success", "summary": "执行摘要"}

    def invoke(self, route, *arguments):
        return flow.cli(["run", route, "--workspace", str(self.workspace), *arguments])

    def test_stdin_preserves_utf8_and_dispatches_one_read_task(self):
        stream = io.TextIOWrapper(io.BytesIO("含 BOM 的任务\n第二行".encode("utf-8-sig")))
        with patch.object(sys, "stdin", stream):
            result = self.invoke("review")
        self.worker.assert_called_once()
        agent_id, agent, model, level, task, workspace = self.worker.call_args.args
        self.assertEqual((result["agent"], result["model"], result["level"]), (agent_id, model, level))
        self.assertEqual(workspace, self.workspace)
        self.assertEqual(task, {"brief": "含 BOM 的任务\n第二行", "access": "read",
                                "kind": "text", "refs": [], "outputs": []})
        self.assertEqual(list(workspace.iterdir()), [])

    def test_write_can_deliver_code_changes_without_declaring_an_output(self):
        def edit(agent_id, agent, model, level, task, workspace):
            self.assertEqual(task["access"], "write")
            (workspace / "main.py").write_text("x = 1\n")
            return {"status": "success", "summary": "更新 main.py 中的默认值"}

        self.worker.side_effect = edit
        result = self.invoke("implementation", "--access", "write", "--brief", "修改默认值")
        self.assertEqual(result["summary"], "更新 main.py 中的默认值")
        self.assertEqual(result["outputs"], [])
        self.assertEqual([p.name for p in self.workspace.iterdir()], ["main.py"])

    def test_project_brief_refs_and_outputs_flow_to_worker(self):
        brief = self.workspace / "说明.txt"
        brief.write_text("依据数值绘图", encoding="utf-8-sig")
        (self.workspace / "输入.csv").write_text("amount\n3\n", encoding="utf-8")

        def draw(agent_id, agent, model, level, task, workspace):
            self.assertEqual(task["kind"], "files")
            self.assertEqual(task["brief"], "依据数值绘图")
            self.assertEqual(task["refs"], ["输入.csv"])
            (workspace / "图表.png").write_bytes(png_bytes())
            return {"status": "success", "summary": "已绘制"}

        self.worker.side_effect = draw
        result = self.invoke("implementation", "--access", "write", "--brief-file", str(brief),
                             "--ref", "输入.csv", "--output", "图表.png")
        self.assertEqual((result["status"], result["outputs"]), ("success", ["图表.png"]))

    def test_invalid_paths_and_access_stop_before_dispatch(self):
        outside = self.workspace.parent / "outside.txt"
        outside.write_text("private", encoding="utf-8")
        for args in [
            ["--brief-file", str(outside)],
            ["--brief-file", "../outside.txt"],
            ["--brief", "a", "--ref", "../outside.txt"],
            ["--brief", "a", "--ref", "missing.txt"],
            ["--brief", "a", "--output", "new.txt"],
            ["--brief", "a", "--access", "write", "--output", "x", "--output", "x/y"],
        ]:
            with self.subTest(args=args), self.assertRaises((ValueError, OSError)):
                self.invoke("implementation", *args)
        self.worker.assert_not_called()

    def test_redirected_parent_refused_before_and_after_dispatch(self):
        link = self.workspace / "linked"
        outside = self.workspace.parent / "outside"
        outside.mkdir()
        (outside / "file").write_text("external", encoding="utf-8")

        def redirect(*args):
            if sys.platform == "win32":
                # Creating a directory junction works without symlink privileges.
                import _winapi
                _winapi.CreateJunction(str(outside), str(link))
            else:
                link.symlink_to(outside, target_is_directory=True)
            return {"status": "success", "summary": "done"}

        self.worker.side_effect = redirect
        result = self.invoke("implementation", "--brief", "write", "--access", "write", "--output", "linked/file")
        self.assertEqual(result["status"], "failed")
        self.assertFalse(result["outputs"])
        with self.assertRaises(flow.Invalid):
            self.invoke("implementation", "--brief", "write", "--access", "write", "--output", "linked/file")
        self.worker.assert_called_once()

    def test_missing_empty_unchanged_outputs_override_worker_success(self):
        path = self.workspace / "result.txt"
        for value in (None, b"", b"previous output"):
            if value is not None:
                path.write_bytes(value)
            with self.subTest(value=value):
                result = self.invoke("implementation", "--access", "write", "--output", path.name, "--brief", "edit")
                self.assertEqual(result["status"], "failed")
                self.assertEqual(result["outputs"], [])
                self.assertEqual(result["worker_summary"], "执行摘要")

    def test_configured_override_and_agy_conversation(self):
        route = flow.config()["routes"]["tech_validation"]
        override = [arg for key in flow.BINDING for arg in ("--" + key, route[key])]
        result = self.invoke("documentation", "--brief", "continue", "--conversation", "prev-7", *override)
        self.assertEqual(result["agent"], route["agent"])
        self.assertEqual(self.worker.call_args.args[4]["conversation"], "prev-7")
        with self.assertRaises(flow.Invalid):
            self.invoke("review", "--brief", "a", "--agent", "codex")
        with self.assertRaises(flow.Invalid):
            self.invoke("review", "--brief", "a", "--conversation", "prev-7")
        with self.assertRaisesRegex(flow.Invalid, "Claude Desktop"):
            self.invoke("documentation")
        self.worker.assert_called_once()

    def test_image_requires_write_png_and_codex(self):
        for args in ([], ["--output", "out.jpg"], ["--access", "read", "--output", "out.png"]):
            with self.subTest(args=args), self.assertRaises(flow.Invalid):
                self.invoke("image", "--brief", "draw", *args)
        route = flow.config()["routes"]["tech_validation"]
        override = [arg for key in flow.BINDING for arg in ("--" + key, route[key])]
        with self.assertRaisesRegex(flow.Invalid, "Codex"):
            self.invoke("image", "--brief", "draw", "--output", "out.png", *override)
        self.worker.assert_not_called()

    def test_png_integrity_changed_content_and_provenance(self):
        png = png_bytes()
        bad_crc = png[:-1] + bytes([png[-1] ^ 1])
        for data, provenance, hash_correct, expected in [
            (png, "native_tool_event", True, "success"),
            (png, "current_thread_original", True, "success"),
            (png, "artifact_and_worker_report_only", True, "success"),
            (bad_crc, "native_tool_event", True, "failed"),
            (png, "native_tool_event", False, "failed"),
            (png, "", True, "failed"),
        ]:
            path = self.workspace / "out.png"
            path.unlink(missing_ok=True)

            def draw(agent_id, agent, model, level, task, workspace):
                self.assertEqual((task["kind"], task["access"]), ("image", "write"))
                path.write_bytes(data)
                sha = hashlib.sha256(data).hexdigest() if hash_correct else "stale"
                return {"status": "success", "summary": "图像结果", "evidence": {
                    "image_provenance": provenance, "output_sha256": {"out.png": sha}}}

            self.worker.side_effect = draw
            with self.subTest(provenance=provenance, hash_correct=hash_correct, expected=expected):
                result = self.invoke("image", "--brief", "draw", "--output", "out.png")
                self.assertEqual(result["status"], expected)
                self.assertEqual(result["outputs"], ["out.png"] if expected == "success" else [])

    def test_catalog_and_check_launch_no_inference(self):
        catalog = subprocess.run([sys.executable, "-B", str(ROOT / "scripts/flow.py"), "catalog",
                                  "--workspace", str(self.workspace)], capture_output=True, check=True)
        listing = json.loads(catalog.stdout)
        route = listing["routes"]["review"]
        self.assertIn(route["level"], listing["agents"][route["agent"]]["models"][route["model"]]["levels"])
        with patch.object(workers, "check_worker", return_value={"status": "success", "summary": "installed"}) as probe:
            checked = flow.cli(["check", "--workspace", str(self.workspace)])
        self.assertEqual(checked["status"], "ok")
        self.assertEqual(checked["agents"]["claude"]["status"], "native")
        self.assertEqual({call.args[0] for call in probe.call_args_list}, {"codex", "antigravity"})
        self.worker.assert_not_called()
        self.assertEqual(list(self.workspace.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
