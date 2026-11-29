from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import sqlite3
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

    def test_agy_ask_uses_read_only_consultants(self):
        prompt = '受众是新手，按钮写着 "开启 & 保存"。'
        for options, route in (([], "alternatives"), (["--copy"], "reader_feedback")):
            with self.subTest(route=route):
                result = flow.cli(["agy-ask", *options, str(self.workspace), prompt])
                task = self.worker.call_args.args[4]
                self.assertEqual((result["agent"], result["route"], task["access"]), ("antigravity", route, "read"))
                self.assertIn(prompt, task["brief"])
                self.assertEqual("待核实" in task["brief"], bool(options))
                self.assertNotIn("conversation", task)

    def test_consultant_model_defaults_and_rejected_settings_preserve_copy_role(self):
        cmd = ["agy-ask", "--copy", str(self.workspace), "核对承诺"]
        result = flow.cli(cmd + ["--model", "gemini-4-neon"])
        self.assertEqual((result["agent"], result["model"], result["level"]),
                         ("antigravity", "gemini-4-neon", "high"))
        self.assertIn("待核实", self.worker.call_args.args[4]["brief"])
        for options in (["--model", "gpt-6.2-sol"], ["--level", "ultra"]):
            with self.subTest(options=options), self.assertRaises(flow.Invalid):
                flow.cli(cmd + options)
        cfg = flow.config()
        cfg["agents"]["antigravity"]["models"]["gemini-4-neon"]["default"] = None
        with patch.object(flow, "config", return_value=cfg):
            with self.assertRaisesRegex(flow.Invalid, "--level"):
                flow.cli(cmd + ["--model", "gemini-4-neon"])
            result = flow.cli(cmd + ["--model", "gemini-4-neon", "--level", "low"])
        self.assertEqual(result["level"], "low")
        self.assertEqual(self.worker.call_count, 2)

    def test_codex_resume_inherits_last_dispatched_model_and_effort(self):
        session_id = "21b11902-6643-4ba6-80d5-c016533450da"
        self.worker.return_value.update(conversation_id=session_id)
        cmd = ["codex-worker", str(self.workspace), "补测"]
        resume = cmd + ["--resume", session_id]
        turns = [
            (cmd + ["--model", "gpt-6.2-sol", "--level", "ultra"], "gpt-6.2-sol", "ultra"),
            (resume, "gpt-6.2-sol", "ultra"),
            (resume + ["--level", "medium"], "gpt-6.2-sol", "medium"),
            (resume, "gpt-6.2-sol", "medium"),
            (resume + ["--model", "gpt-6.2-astra"], "gpt-6.2-astra", "low"),
            (resume, "gpt-6.2-astra", "low"),
        ]
        with patch.dict(os.environ, STEAM_STATE_DIR=str(self.workspace.parent / "state")):
            for arguments, model, level in turns:
                with self.subTest(arguments=arguments):
                    result = flow.cli(arguments)
                    self.assertEqual((result["model"], result["level"]), (model, level))
                    self.assertEqual(self.worker.call_args.args[2:4], (model, level))
                    self.assertTrue(self.worker.call_args.args[4]["persist_codex"])

    def test_failed_model_switch_preserves_previous_resume_settings(self):
        session_id = "89ab4a31-3fe4-43c3-a133-0881233c3219"
        self.worker.return_value.update(conversation_id=session_id)
        cmd = ["codex-worker", str(self.workspace), "实现"]
        resume = cmd + ["--resume", session_id]
        with patch.dict(os.environ, STEAM_STATE_DIR=str(self.workspace.parent / "state")):
            flow.cli(cmd + ["--model", "gpt-6.2-sol", "--level", "high"])
            self.worker.return_value["status"] = "failed"
            attempted = flow.cli(resume + ["--model", "gpt-6.2-astra", "--level", "ultra"])
            self.assertEqual((attempted["status"], attempted["model"]), ("failed", "gpt-6.2-astra"))
            self.worker.return_value["status"] = "success"
            retry = flow.cli(resume)
            self.assertEqual((retry["model"], retry["level"]), ("gpt-6.2-sol", "high"))

    def test_dash_prefixed_briefs_and_reserved_cli_options(self):
        for prompt in ("---\n核对", "--原文"):
            with self.subTest(prompt=prompt):
                flow.cli(["agy-ask", "--copy", str(self.workspace), prompt])
                self.assertTrue(self.worker.call_args.args[4]["brief"].endswith(prompt))
                self.invoke("review", "--brief", prompt, "--access", "read")
                self.assertEqual(self.worker.call_args.args[4]["brief"], prompt)
        flow.cli(["agy-ask", str(self.workspace), "--", "--help"])
        self.assertEqual(self.worker.call_args.args[4]["brief"], "--help")
        self.worker.reset_mock()
        for arguments, expected in ((["codex-browser", "--help"], 0), (["agy-ask", "--copy", str(self.workspace)], 2),
                                    (["codex-worker", str(self.workspace), "任务", "--level"], 2)):
            with self.subTest(arguments=arguments), redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    flow.cli(arguments)
                self.assertEqual(error.exception.code, expected)
        self.worker.assert_not_called()

    def test_dash_prefixed_positional_before_options_in_each_entry(self):
        original_dir = Path.cwd()
        os.chdir(self.workspace)
        self.addCleanup(os.chdir, original_dir)
        entries = [
            (["agy-ask", str(self.workspace), "--原文", "--copy"], None),
            (["codex-worker", str(self.workspace), "--原文", "--level=high"], "c45069b6-c584-48dc-9b82-01c20b1f8a23"),
            (["codex-browser", "--原文", "--level", "high"], "9f027cf5-d60c-48b1-8210-6261e9c40543"),
        ]
        with patch.dict(os.environ, STEAM_STATE_DIR=str(self.workspace.parent / "state")):
            for arguments, session_id in entries:
                with self.subTest(arguments=arguments):
                    self.worker.return_value["conversation_id"] = session_id
                    report = flow.cli(arguments)
                    self.assertEqual(report["status"], "success")
                    self.assertTrue(self.worker.call_args.args[4]["brief"].endswith("--原文"))
                    if session_id:
                        self.assertEqual(report["level"], "high")
                    else:
                        self.assertEqual(report["route"], "reader_feedback")

    def test_browser_explicit_target_urls_are_validated_and_forwarded_in_order(self):
        original_dir = Path.cwd()
        os.chdir(self.workspace)
        self.addCleanup(os.chdir, original_dir)
        document = self.workspace / "page.html"
        document.write_text("<title>sample</title>", encoding="utf-8")
        targets = ["https://example.org/a?b=2", "http://example.net/b", document.as_uri()]
        flags = [token for url in targets for token in ("--target-url", url)]
        self.worker.return_value["conversation_id"] = "a4864a65-fe31-4496-bf21-7e20d90ef021"
        with patch.dict(os.environ, STEAM_STATE_DIR=str(self.workspace.parent / "state")):
            result = flow.cli(["codex-browser", "--背景为 https://other.example/", *flags])
            self.assertEqual(result["status"], "success")
            self.assertEqual(self.worker.call_args.args[4]["target_urls"], targets)
            flow.cli(["codex-browser", "从简报推断目标"])
            self.assertNotIn("target_urls", self.worker.call_args.args[4])
            self.worker.reset_mock()
            for value in ("https://", "javascript:alert(1)", "https://example:secret@example.org/a"):
                with self.subTest(value=value), self.assertRaisesRegex(flow.Invalid, "--target-url"):
                    flow.cli(["codex-browser", "--target-url", value, "查看页面"])
            self.worker.assert_not_called()

    def test_legacy_session_can_keep_its_id_after_explicit_model_selection(self):
        session_id = "8b8928ee-8d36-4f31-a8bb-bf73a542b30c"
        self.worker.return_value.update(conversation_id=session_id)
        state = self.workspace.parent / "state"
        state.mkdir()
        db = sqlite3.connect(state / "sessions.sqlite3")
        try:
            with db:
                db.execute("CREATE TABLE sessions (id TEXT PRIMARY KEY, role TEXT, workspace TEXT)")
                db.execute("INSERT INTO sessions VALUES (?, 'worker', ?)",
                           (session_id, os.path.normcase(str(self.workspace))))
        finally:
            db.close()
        cmd = ["codex-worker", "--resume", session_id, str(self.workspace), "补测"]
        with patch.dict(os.environ, STEAM_STATE_DIR=str(state)):
            with self.assertRaisesRegex(flow.Invalid, "旧会话.*--model"):
                flow.cli(cmd)
            self.worker.assert_not_called()
            flow.cli(cmd + ["--model", "gpt-6.2-sol", "--level", "high"])
            result = flow.cli(cmd)
        self.assertEqual((result["conversation_id"], result["model"], result["level"]),
                         (session_id, "gpt-6.2-sol", "high"))

    def test_codex_commands_bind_confirmed_id_to_role_and_current_worktree(self):
        session_id = "f1349781-7ebf-4fbb-88f7-fe7bcda83141"
        self.worker.return_value.update(conversation_id=session_id)
        state = self.workspace.parent / "state"
        scope = str(self.workspace)
        original_dir = Path.cwd()
        os.chdir(self.workspace)
        self.addCleanup(os.chdir, original_dir)
        with patch.dict(os.environ, STEAM_STATE_DIR=str(state)):
            fresh = flow.cli(["codex-worker", scope, "实现 & 验证"])
            task = self.worker.call_args.args[4]
            self.assertEqual((fresh["route"], task["role"], task["access"]), ("implementation", "worker", "write"))
            self.assertTrue(task["persist_codex"])
            self.assertNotIn("conversation", task)
            again = flow.cli(["codex-worker", "--resume", session_id, scope, "补测"])
            self.assertEqual(again["conversation_id"], session_id)
            self.assertEqual(self.worker.call_args.args[4]["conversation"], session_id)
            for arguments in (["codex-worker", "--resume", session_id, str(state), "错目录"],
                              ["codex-browser", "--resume", session_id, "错角色"],
                              ["codex-worker", "--resume", "unknown", scope, "错 ID"]):
                with self.subTest(arguments=arguments), self.assertRaises(flow.Invalid):
                    flow.cli(arguments)
        self.assertEqual(self.worker.call_count, 2)
        self.assertEqual(list(self.workspace.iterdir()), [])

    def test_browser_workspace_and_resume_require_confirmed_id(self):
        session_id = "87d68958-0f90-4b97-9ab2-54bc49dc6cf7"
        original_dir = Path.cwd()
        os.chdir(self.workspace)
        self.addCleanup(os.chdir, original_dir)
        with patch.dict(os.environ, STEAM_STATE_DIR=str(self.workspace.parent / "state")):
            no_id = flow.cli(["codex-browser", "--level", "xhigh", "查看按钮"])
            self.assertEqual(no_id["status"], "failed")
            args = self.worker.call_args.args
            self.assertEqual((args[4]["role"], args[4]["access"], args[5]), ("browser", "read", self.workspace))
            self.assertEqual(args[2:4], (flow.config()["routes"]["browser"]["model"], "xhigh"))
            self.worker.return_value = {"status": "failed", "summary": "页面需要登录", "conversation_id": session_id}
            blocked = flow.cli(["codex-browser", "--access", "write", "保存页面截图"])
            self.assertEqual((blocked["status"], blocked["conversation_id"]), ("failed", session_id))
            self.assertEqual(self.worker.call_args.args[4]["access"], "write")
            self.worker.return_value = {"status": "success", "summary": "观察结果", "conversation_id": session_id}
            resumed = flow.cli(["codex-browser", "--resume", session_id, "再查看"])
            self.assertEqual((resumed["route"], resumed["conversation_id"]), ("browser", session_id))
            self.assertEqual(self.worker.call_args.args[4]["conversation"], session_id)
            self.assertEqual(self.worker.call_args.args[4]["access"], "read")
        self.assertEqual(list(self.workspace.iterdir()), [])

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
        self.assertEqual(checked["browser"]["status"], "unverified")
        self.assertEqual({call.args[0] for call in probe.call_args_list}, {"codex", "antigravity"})
        self.worker.assert_not_called()
        self.assertEqual(list(self.workspace.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
