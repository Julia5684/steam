"""Exercise the Desktop-facing command with local stand-ins for the vendor CLIs."""
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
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
assert sys.argv[sys.argv.index("--model") + 1] == "gpt-6.2-astra"
assert "--ephemeral" in sys.argv
assert "复测说明" in sys.stdin.buffer.read().decode("utf-8")
pathlib.Path("复测.txt").write_text("完成对照", encoding="utf-8")
print(json.dumps({"type": "item.completed", "item": {"type": "agent_message",
                  "text": json.dumps({"status": "success", "summary": "已记录"})}}))
print(json.dumps({"type": "turn.completed"}))
"""

THREAD = "019bf1d9-7b99-77a1-9ae2-1fe7209334c0"
OTHER = "019bf1d9-7b99-77a1-9ae2-1fe7209334c1"
FAKE_PERSISTENT = r"""
import json, pathlib, sys
if sys.argv[1:] == ["login", "status"]:
    print("Logged in using ChatGPT")
    sys.exit(0)
args = sys.argv[1:]
assert args[:3] == ["exec", "--sandbox", "read-only"]
assert "--ephemeral" not in args and "--last" not in args
assert 'approval_policy="never"' in args and "--json" in args and "--output-schema" in args
assert args[-1] == "-"
prompt = sys.stdin.buffer.read().decode("utf-8")
state = pathlib.Path("cli-state")
if state.exists():
    thread = state.read_text()
    assert args[3] == "resume" and args[-2] == thread and "第二轮" in prompt
else:
    assert "resume" not in args and "第一轮" in prompt
    thread = "019bf1d9-7b99-77a1-9ae2-1fe7209334c0"
    state.write_text(thread)
print(json.dumps({"type": "thread.started", "thread_id": thread}))
print(json.dumps({"type": "item.completed", "item": {"type": "agent_message",
                  "text": json.dumps({"status": "success", "summary": "完成"})}}))
print(json.dumps({"type": "turn.completed"}))
"""


class ExternalDispatchTests(unittest.TestCase):
    def test_local_chrome_mcp_uses_existing_browser_and_respects_configured_server(self):
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            name = "chrome-devtools-mcp"
            package = home / ".cache" / "steam" / "chrome-devtools" / "node_modules" / name
            package.mkdir(parents=True)
            (package / "package.json").write_text(json.dumps({"name": name, "bin": {name: "cli.js"}}))
            (package / "cli.js").touch()
            node = str(home / "Node runtime" / "node.exe")
            codex = ["codex"]
            with patch.object(Path, "home", return_value=home), \
                 patch.object(workers.shutil, "which", side_effect=lambda tool: node if tool == "node" else None), \
                 patch.object(workers.subprocess, "run") as probe:
                probe.return_value = subprocess.CompletedProcess([], 1)
                opts = workers._chrome_devtools_options(codex, home)
                self.assertIn("mcp_servers.chrome-devtools.command=" + json.dumps(node), opts)
                args = json.loads(next(s.partition("=")[2] for s in opts if s.startswith("mcp_servers.chrome-devtools.args=")))
                self.assertEqual(args[:2], [str((package / "cli.js").resolve()), "--autoConnect"])
                self.assertNotIn("--isolated", args)
                probe.return_value = subprocess.CompletedProcess([], 0)
                self.assertEqual(workers._chrome_devtools_options(codex, home), [])
                self.assertEqual(probe.call_args.args[0], ["codex", "mcp", "get", "chrome-devtools"])
                self.assertEqual(probe.call_args.kwargs["stdout"], subprocess.DEVNULL)

    def test_codex_persistent_first_turn_then_exact_resume_with_same_permissions(self):
        with tempfile.TemporaryDirectory() as tmp:
            cmd = [sys.executable, "-I", "-X", "utf8", "-c", FAKE_PERSISTENT]
            task = {"kind": "text", "role": "worker", "persist_codex": True, "access": "read",
                    "brief": "第一轮", "refs": [], "outputs": []}
            with patch.object(workers, "_command", return_value=cmd):
                first = workers.run_worker("codex", {"adapter": "codex"}, "sol", "high", task, Path(tmp))
                self.assertEqual(first["status"], "success", first)
                self.assertEqual(first["conversation_id"], THREAD)
                task.update(brief="第二轮", conversation=first["conversation_id"])
                second = workers.run_worker("codex", {"adapter": "codex"}, "sol", "high", task, Path(tmp))
                self.assertEqual(second, first)

    def test_chrome_requires_live_page_evidence_and_matching_thread(self):
        task = {"kind": "text", "role": "browser", "persist_codex": True, "access": "read",
                "brief": "读取指定页", "refs": [], "outputs": []}
        snapshot = ('var proofTab = await cua.getTab("37", {browser: "chrome"}); '
                    'nodeRepl.write(JSON.stringify({url: await proofTab.url(), dom: await proofTab.playwright.domSnapshot()}));')
        url = "https://example.test/source"
        result = {"content": [{"type": "text", "text": json.dumps({"url": url, "dom": '- heading "Example"'})}]}
        chrome = {"type": "mcp_tool_call", "server": "cua_repl", "tool": "js", "arguments": {"code": snapshot},
                  "status": "completed", "result": result}
        root = f'## Latest page snapshot\nuid=1_0 RootWebArea url="{url}"\n  uid=1_1 link "Other" url="https://other.test/"'
        def google(text, tool="take_snapshot", args=None):
            return {**chrome, "server": "chrome-devtools", "tool": tool, "arguments": args or {},
                    "result": {"content": [{"type": "text", "text": text}]}}
        receipt = {"type": "agent_message", "text": json.dumps({"status": "success", "summary": "done"})}

        def run(items, threads=(THREAD,), **overrides):
            def invoke(argv, workspace, adapter, prompt, event, *, browser):
                self.assertTrue(browser)
                self.assertIn("browser_use_external", argv)
                self.assertIn("plugins.unified-computer-use@openai-bundled.enabled=true", argv)
                self.assertIn('approval_policy="on-request"', argv)
                self.assertIn('approvals_reviewer="auto_review"', argv)
                for thread in threads:
                    event({"type": "thread.started", "thread_id": thread})
                for item in [*items, receipt]:
                    event({"type": "item.completed", "item": item})
                event({"type": "turn.completed"})
                return ""
            with patch.object(workers, "_command", return_value=["codex"]), patch.object(workers, "_login"), \
                 patch.object(workers, "_invoke", side_effect=invoke), patch.object(workers, "_chrome_devtools_options", return_value=[]):
                return workers.run_worker("codex", {"adapter": "codex"}, "sol", "high", {**task, **overrides}, Path.cwd())

        for item in (chrome, google(root)):
            proof = run([item], conversation=THREAD, brief="请读取 " + url)
            self.assertEqual(proof["status"], "success", proof)
            self.assertEqual(proof["evidence"]["server"], item["server"])
            self.assertEqual(proof["evidence"]["url"], url)
        for item in ({"type": "command_execution", "command": "curl example.com"},
                     {**chrome, "server": "node_repl"},
                     {**chrome, "arguments": {"code": 'nodeRepl.write("fabricated")'}},
                     {**chrome, "arguments": {"code": snapshot.replace('"chrome"', '"iab"')}},
                     {**chrome, "result": {"isError": True, **result}},
                     {**chrome, "status": "failed"}, {**chrome, "result": {}},
                     google("Local browser access is unavailable for this chat"),
                     google(root.replace(url, "about:blank")), google(root.splitlines()[1]),
                     google("Screenshot saved", "take_screenshot")):
            report = run([item])
            self.assertEqual(report["status"], "failed", item)
            self.assertEqual(report["conversation_id"], THREAD)
        for threads in ((), ("task-name",), (OTHER,), (THREAD, OTHER)):
            report = run([chrome], threads=threads, conversation=THREAD)
            self.assertEqual(report["status"], "failed")
            self.assertNotIn("conversation_id", report)
        denied = {**chrome, "status": "failed", "error": {"message": "The reviewer denied this tool call."}}
        failed = run([denied, chrome])
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(failed["conversation_id"], THREAD)
        self.assertEqual(run([google("The user declined the browser permission request."), chrome])["status"], "failed")
        unavailable = {**chrome, "status": "failed", "error": {"message": "Local browser access is unavailable for this chat"}}
        self.assertEqual(run([unavailable, google(root)])["status"], "success")
        self.assertEqual(run([google(root)], brief="读取 https://other.test/")["status"], "failed")
        second = google(root.replace(url, "https://example.test/final"))
        visited = run([google(root), second], brief="从 " + url + " 点开链接")
        self.assertEqual([p["url"] for p in visited["evidence"]["pages"]], [url, "https://example.test/final"])
        nav = google("## Pages\n1: about:blank\n2: " + url + " [selected]", "new_page", {"url": "https://example.test/old"})
        redirect = run([nav, google(root)], brief="读取 https://example.test/old")
        self.assertEqual(redirect["evidence"]["pages"][0]["requested_urls"], ["https://example.test/old"])
        self.assertEqual(run([nav, second], brief="读取 https://example.test/old")["status"], "failed")
        two = "核对 " + url + " 与 https://example.test/final"
        self.assertEqual(run([google(root), second], brief=two)["status"], "success")
        self.assertEqual(run([second], brief=two)["evidence"]["missing_urls"], [url])
        unrelated = google(root.replace(url, "https://unrelated.test/"))
        self.assertEqual(run([unrelated], brief=two)["evidence"]["missing_urls"], [url, "https://example.test/final"])
        self.assertEqual(run([google(root)], brief=two, target_urls=[url])["status"], "success")
        wiki = "https://example.test/wiki/Title_(topic)"
        self.assertEqual(workers._brief_urls("见[页面](" + wiki + ")。"), [wiki])
        self.assertEqual(run([google(root.replace(url, wiki))], brief="核对 " + wiki)["status"], "success")

    def test_chrome_refusal_stops_child_before_further_browser_work(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            grandchild = "import time, pathlib; time.sleep(1.5); pathlib.Path('orphan').touch()"
            child = ("import json, pathlib, subprocess, sys, time\n"
                     f"subprocess.Popen([sys.executable, '-c', {grandchild!r}])\n"
                     'print(json.dumps({"type":"denied"}), flush=True)\n'
                     'print(json.dumps({"type":"next"}), flush=True)\n'
                     "time.sleep(2)\npathlib.Path('continued').touch()\n")
            seen = []
            def consume(event):
                seen.append(event["type"])
                if event["type"] == "denied":
                    raise workers.ChromeRefused("refused")
            with self.assertRaises(workers.ChromeRefused):
                workers._invoke([sys.executable, "-c", child], work, "codex", "", consume, browser=True)
            self.assertEqual(seen, ["denied"])
            self.assertFalse((work / "continued").exists())
            time.sleep(1.8)
            self.assertFalse((work / "orphan").exists())

    def test_malformed_browser_stream_stops_descendants_after_vendor_launcher_exits(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            late = "import time, pathlib; time.sleep(1.5); pathlib.Path('continued').touch()"
            early = ("import subprocess, sys\n"
                     f"subprocess.Popen([sys.executable, '-c', {late!r}])\n"
                     "print('malformed', flush=True)\n")
            seen = []
            with self.assertRaisesRegex(workers.WorkerError, "CLI 事件"):
                workers._invoke([sys.executable, "-c", early], work, "codex", "", seen.append, browser=True)
            self.assertEqual(seen, [])
            time.sleep(1.8)
            self.assertFalse((work / "continued").exists())

    @unittest.skipUnless(os.name == "posix", "POSIX signals and process groups")
    def test_desktop_sigterm_cleans_private_browser_group(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace = Path(tmp)
            leaf = ("import pathlib,time; pathlib.Path('ready').touch(); time.sleep(1); "
                    "pathlib.Path('continued').touch()")
            mid = f"import subprocess,sys; subprocess.run([sys.executable, '-c', {leaf!r}])"
            parent = ("import sys; from pathlib import Path; "
                      f"sys.path.insert(0, {str(Path(workers.__file__).parent)!r}); import workers; "
                      f"workers._invoke([sys.executable, '-c', {mid!r}], Path.cwd(), 'codex', '', lambda e: None, browser=True)")
            with subprocess.Popen([sys.executable, "-c", parent], cwd=workspace, start_new_session=True) as host:
                for _ in range(100):
                    if (workspace / "ready").exists():
                        break
                    time.sleep(0.03)
                self.assertTrue((workspace / "ready").exists())
                os.killpg(host.pid, signal.SIGTERM)
                self.assertEqual(host.wait(timeout=5), 128 + signal.SIGTERM)
                time.sleep(1.1)
                self.assertFalse((workspace / "continued").exists())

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
