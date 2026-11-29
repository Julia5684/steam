"""Focused regressions for concurrent handoffs, recovery and plan revisions."""
import copy
from pathlib import Path
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import flow


class ConcurrentFlowTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="steam-flow-test-")
        self.workspace = Path(self.directory.name).resolve()
        self.cfg = flow.config()
        self.config_patch = patch.object(flow, "config", lambda: copy.deepcopy(self.cfg))
        self.config_patch.start()
        self.sync_patch = patch("sync_supervisor.check_synced")
        self.sync_patch.start()

    def tearDown(self):
        self.sync_patch.stop()
        self.config_patch.stop()
        self.directory.cleanup()

    def run_for(self, rows):
        steps = flow.validate({"steps":rows}, self.cfg, self.workspace)
        return flow.new_run(self.cfg, self.workspace, steps)

    def row(self, sid, route="project_analysis", needs=None):
        return {"id":sid, "route":route, "brief":"test", "needs":needs or []}

    def workers(self, run_worker):
        return patch.dict(sys.modules, {"workers":types.SimpleNamespace(
            run_worker=run_worker, read_progress=lambda directory: {})})

    def test_independent_steps_overlap_without_duplicate_dispatch(self):
        run = self.run_for([self.row("a"), self.row("b")])
        first = threading.Event()
        both = threading.Event()
        release = threading.Event()
        calls, results, errors = [], [], []

        def worker(*args, **kwargs):
            calls.append(args[6].name)
            first.set()
            if len(calls) == 2:
                both.set()
            self.assertTrue(release.wait(5))
            return {"status":"success", "summary":"done"}

        def invoke(sid):
            try:
                results.append(flow.concurrent_advance(run, one_step=True, step_id=sid))
            except BaseException as error:
                errors.append(error)

        with self.workers(worker):
            a = threading.Thread(target=invoke, args=("a",))
            b = threading.Thread(target=invoke, args=("b",))
            a.start()
            self.assertTrue(first.wait(3))
            try:
                with self.assertRaises(flow.Busy):
                    flow.concurrent_advance(run, one_step=True, step_id="a")
                b.start()
                self.assertTrue(both.wait(3))
                status = flow.query_result(run)
                self.assertEqual(status["status"], "running")
                self.assertEqual(set(status["active_steps"]), {"a", "b"})
                self.assertFalse(status["progress"]["all_settled"])
            finally:
                release.set()
                a.join(5)
                if b.ident:
                    b.join(5)
            self.assertEqual(errors, [])
            self.assertEqual(sorted(calls), ["a", "b"])
            self.assertEqual(flow.query_result(run)["status"], "success")

    def test_native_handoff_does_not_block_independent_external_step(self):
        run = self.run_for([self.row("native", "documentation"), self.row("external")])
        with self.workers(lambda *args, **kwargs: {"status":"success", "summary":"external done"}):
            handoff = flow.concurrent_advance(run, one_step=True, step_id="native")
            self.assertIn("claim", handoff["next"])
            out = flow.concurrent_advance(run, one_step=True, step_id="external")
            self.assertEqual(out["status"], "waiting_claude")
            self.assertFalse(out["progress"]["all_settled"])
            reply = self.workspace / "reply.json"
            flow.write_json(reply, {"status":"success", "summary":"native done"})
            done = flow.concurrent_complete(run, "native", handoff["next"]["claim"], str(reply))
            self.assertEqual(done["status"], "success")
            again = flow.concurrent_complete(run, "native", handoff["next"]["claim"], str(reply))
            self.assertEqual(again["status"], "success")

    def test_failure_blocks_dependency_but_independent_work_can_finish(self):
        run = self.run_for([self.row("bad"), self.row("dependent", needs=["bad"]), self.row("other")])
        def worker(*args, **kwargs):
            return {"status":"failed" if args[6].name == "bad" else "success", "summary":"result"}
        with self.workers(worker):
            failed = flow.concurrent_advance(run, one_step=True, step_id="bad")
            self.assertEqual(failed["status"], "ready")
            self.assertFalse(failed["progress"]["all_settled"])
            done = flow.concurrent_advance(run, one_step=True, step_id="other")
            self.assertEqual(done["status"], "failed")
            self.assertTrue(done["progress"]["all_settled"])

    def test_saved_journal_is_reconciled_without_dispatch(self):
        run = self.run_for([self.row("a")])
        state = flow.read_state(run)
        state["steps"][0].update(status="running", started_at=flow.timestamp())
        flow.refresh_status(state)
        flow.write_json(run.state_path, state)
        flow.write_json(run.result_path("a"), {
            "id":"a", "status":"success", "summary":"already done", "outputs":[],
            "finished_at":flow.timestamp()})
        with self.workers(lambda *a, **k: self.fail("must not dispatch")):
            self.assertTrue(flow.query_result(run)["recovery_required"])
            self.assertEqual(flow.concurrent_advance(run, step_id="a")["status"], "success")

    def test_implicit_recovery_persists_interrupted_receipt_and_blocks_dependents(self):
        run = self.run_for([self.row("a"), self.row("dependent", needs=["a"])])
        state = flow.read_state(run)
        state["steps"][0].update(status="running", started_at=flow.timestamp())
        flow.refresh_status(state)
        flow.write_json(run.state_path, state)
        with self.workers(lambda *a, **k: self.fail("must not redispatch")):
            result = flow.concurrent_advance(run, one_step=True)
            self.assertEqual(result["status"], "interrupted")
            self.assertEqual(flow.read_json(run.result_path("a"))["status"], "interrupted")
            self.assertEqual(flow.read_json(run.result_path("dependent"))["status"], "blocked")
            receipt = run.result_path("a").read_bytes()
            self.assertEqual(flow.concurrent_advance(run)["status"], "interrupted")
            self.assertEqual(run.result_path("a").read_bytes(), receipt)

    def test_implicit_recovery_skips_active_lease(self):
        run = self.run_for([self.row("active"), self.row("stale")])
        state = flow.read_state(run)
        for step in state["steps"]:
            step.update(status="running", started_at=flow.timestamp())
        flow.refresh_status(state)
        flow.write_json(run.state_path, state)
        with self.workers(lambda *a, **k: self.fail("must not redispatch")):
            with flow.lock(run, step_id="active"):
                result = flow.concurrent_advance(run, one_step=True)
                self.assertEqual([s["status"] for s in result["steps"]], ["running", "interrupted"])
                self.assertFalse(run.result_path("active").exists())
                again = flow.concurrent_advance(run, one_step=True)
                self.assertEqual(again["steps"][0]["status"], "running")
                self.assertEqual(flow.query_result(run)["active_steps"], ["active"])

    def test_implicit_recovery_commits_native_saved_receipt(self):
        run = self.run_for([self.row("native", "documentation"), self.row("dependent", needs=["native"])])
        with self.workers(lambda *a, **k: self.fail("must not dispatch")):
            handoff = flow.concurrent_advance(run, one_step=True, step_id="native")
            flow.write_json(run.result_path("native"), {
                "id":"native", "status":"success", "summary":"saved native result", "outputs":[],
                "finished_at":flow.timestamp()})
            result = flow.concurrent_advance(run, one_step=True)
            self.assertEqual(result["steps"][0]["status"], "success")
            self.assertEqual(result["ready_steps"], ["dependent"])
            self.assertEqual(flow.read_state(run)["steps"][0]["claim"], handoff["next"]["claim"])

    def test_implicit_continue_skips_native_handoff_without_receipt(self):
        run = self.run_for([self.row("native", "documentation"), self.row("external")])
        with self.workers(lambda *a, **k: {"status":"success", "summary":"done"}):
            flow.concurrent_advance(run, one_step=True, step_id="native")
            result = flow.concurrent_advance(run, one_step=True)
            self.assertEqual([s["status"] for s in result["steps"]], ["needs_claude", "success"])

    def test_implicit_continue_drains_recovery_and_ready_work_then_waits_for_native(self):
        run = self.run_for([self.row("saved"), self.row("stale"),
                            self.row("blocked", needs=["stale"]), self.row("ready", needs=["saved"]),
                            self.row("native", "documentation")])
        calls = []
        def worker(*args, **kwargs):
            calls.append(args[6].name)
            return {"status":"success", "summary":"done"}

        with self.workers(worker):
            flow.concurrent_advance(run, one_step=True, step_id="native")
            state = flow.read_state(run)
            for step in state["steps"][:2]:
                step.update(status="running", started_at=flow.timestamp())
            flow.refresh_status(state)
            flow.write_json(run.state_path, state)
            flow.write_json(run.result_path("saved"), {
                "id":"saved", "status":"success", "summary":"saved result", "outputs":[],
                "finished_at":flow.timestamp()})
            result = flow.concurrent_advance(run)
            self.assertEqual([s["status"] for s in result["steps"]],
                             ["success", "interrupted", "blocked", "success", "needs_claude"])
            self.assertEqual(result["status"], "waiting_claude")
            self.assertEqual(calls, ["ready"])
            self.assertEqual(flow.concurrent_advance(run)["status"], "waiting_claude")
            self.assertEqual(calls, ["ready"])

    def test_implicit_continue_recovers_native_receipt_and_runs_dependents(self):
        run = self.run_for([self.row("native", "documentation"), self.row("dependent", needs=["native"])])
        with self.workers(lambda *a, **k: {"status":"success", "summary":"done"}):
            flow.concurrent_advance(run, one_step=True, step_id="native")
            flow.write_json(run.result_path("native"), {
                "id":"native", "status":"success", "summary":"saved native result", "outputs":[],
                "finished_at":flow.timestamp()})
            result = flow.concurrent_advance(run)
            self.assertEqual(result["status"], "success")
            self.assertEqual([s["status"] for s in result["steps"]], ["success", "success"])

    def test_implicit_continue_drains_recovery_and_ready_work_while_other_step_is_active(self):
        run = self.run_for([self.row("active"), self.row("stale"), self.row("ready")])
        state = flow.read_state(run)
        for step in state["steps"][:2]:
            step.update(status="running", started_at=flow.timestamp())
        flow.refresh_status(state)
        flow.write_json(run.state_path, state)
        with self.workers(lambda *a, **k: {"status":"success", "summary":"done"}):
            with flow.lock(run, step_id="active"):
                result = flow.concurrent_advance(run)
                self.assertEqual([s["status"] for s in result["steps"]], ["running", "interrupted", "success"])
                self.assertFalse(run.result_path("active").exists())
                self.assertEqual(flow.query_result(run)["active_steps"], ["active"])

    def test_state_wait_ignores_activity_until_status_changes(self):
        running = {"execution_active":True, "steps":[{"id":"a", "status":"running", "activity":"first"}]}
        activity = copy.deepcopy(running)
        activity["steps"][0]["activity"] = "second"
        finished = {"execution_active":False, "steps":[{"id":"a", "status":"success"}]}
        with patch.object(flow, "query_result", side_effect=[running, activity, finished]), \
             patch.object(flow.time, "sleep") as sleep:
            self.assertEqual(flow.wait_result(None, 1, "state"), finished)
            self.assertEqual(sleep.call_count, 2)
        with patch.object(flow, "query_result", side_effect=[running, activity]), \
             patch.object(flow.time, "sleep") as sleep:
            self.assertEqual(flow.wait_result(None, 1), activity)
            self.assertEqual(sleep.call_count, 1)

    def test_state_wait_returns_when_recovery_needs_attention_while_another_step_is_active(self):
        running = {"execution_active":True, "recovery_required":False, "steps":[
            {"id":"active", "status":"running"}, {"id":"stale", "status":"running"}]}
        recovery = dict(running, recovery_required=True, recovery_steps=["stale"])
        with patch.object(flow, "query_result", side_effect=[running, recovery]), \
             patch.object(flow.time, "sleep") as sleep:
            self.assertEqual(flow.wait_result(None, 60, "state"), recovery)
            self.assertEqual(sleep.call_count, 1)
        with patch.object(flow, "query_result", return_value=recovery), \
             patch.object(flow.time, "sleep") as sleep:
            self.assertEqual(flow.wait_result(None, 60, "state"), recovery)
            sleep.assert_not_called()
        activity = copy.deepcopy(recovery)
        activity["steps"][0]["activity"] = "new activity"
        with patch.object(flow, "query_result", side_effect=[recovery, activity]), \
             patch.object(flow.time, "sleep") as sleep:
            self.assertEqual(flow.wait_result(None, 60), activity)
            self.assertEqual(sleep.call_count, 1)

    def test_result_cli_passes_wait_mode(self):
        with patch.object(sys, "argv", ["flow.py", "result", "--run-dir", "saved", "--wait", "60",
                                        "--wait-for", "state"]), \
             patch.object(flow, "owned_run", return_value="run"), \
             patch.object(flow, "wait_result", return_value={"status":"running"}) as wait:
            self.assertEqual(flow.cli(), {"status":"running"})
            wait.assert_called_once_with("run", 60, "state")

    def test_plan_marks_truncated_brief_without_changing_saved_input(self):
        row = dict(self.row("a"), brief="x" * 606)
        run = self.run_for([row])
        state = flow.read_state(run)
        result = flow.show_plan(self.cfg, self.workspace, state["steps"], run)
        self.assertTrue(result["steps"][0]["brief_truncated"])
        self.assertEqual(len(result["steps"][0]["brief"]), 600)
        self.assertEqual(state["steps"][0]["brief"], row["brief"])

    def test_revision_preserves_success_and_archives_explicit_retry(self):
        run = self.run_for([self.row("done"), self.row("bad")])
        def worker(*args, **kwargs):
            return {"status":"failed" if args[6].name == "bad" else "success", "summary":"result"}
        with self.workers(worker):
            flow.concurrent_advance(run, one_step=True, step_id="done")
            flow.concurrent_advance(run, one_step=True, step_id="bad")
            spec = flow.saved_spec(flow.read_state(run))
            spec["steps"][1]["brief"] = "retry after diagnosing failure"
            spec["retry"] = ["bad"]
            revised = flow.revise(run, spec)
            self.assertEqual(revised["status"], "ready")
            self.assertEqual(revised["steps"][0]["status"], "success")
            self.assertTrue((run.step_dir("bad") / "attempts" / "1" / "step-result.json").is_file())
            self.assertFalse(run.result_path("bad").exists())
            spec["steps"][0]["brief"] = "illegally change completed work"
            with self.assertRaises(flow.Invalid):
                flow.revise(run, spec)

    def test_binding_override_and_agent_guard(self):
        row = self.row("a")
        row.update(agent="codex", model="gpt-6.2-sol", level="high")
        run = self.run_for([row])
        with self.workers(lambda *args, **kwargs: {"status":"success", "summary":"done"}):
            with self.assertRaises(flow.Invalid):
                flow.concurrent_advance(run, step_id="a", expected_agent="antigravity")
            result = flow.concurrent_advance(run, step_id="a", expected_agent="codex")
            self.assertEqual(result["steps"][0]["model"], "gpt-6.2-sol")

    def test_revision_recovers_after_cleanup_before_state_commit(self):
        run = self.run_for([self.row("bad")])
        with self.workers(lambda *args, **kwargs: {"status":"failed", "summary":"old failure"}):
            flow.concurrent_advance(run, step_id="bad")
            spec = flow.saved_spec(flow.read_state(run))
            spec["retry"] = ["bad"]
            original_write = flow.write_json
            def fail_commit(path, value):
                if path == run.state_path and value.get("revision_id"):
                    raise OSError("simulated power loss before state commit")
                return original_write(path, value)
            with patch.object(flow, "write_json", fail_commit):
                with self.assertRaises(OSError):
                    flow.revise(run, spec)
            self.assertTrue((run.path / "revision.json").exists())
            self.assertTrue((run.step_dir("bad") / "attempts" / "1" / "step-result.json").exists())
            recovered = flow.query_result(run)
            self.assertEqual(recovered["status"], "ready")
            self.assertEqual(recovered["steps"][0]["status"], "pending")
            self.assertFalse((run.path / "revision.json").exists())
            self.assertFalse(run.result_path("bad").exists())

    def test_unknown_write_sets_cannot_overlap(self):
        rows = [dict(self.row(sid, "implementation"), access="write") for sid in ("a", "b")]
        run = self.run_for(rows)
        state = flow.read_state(run)
        state["steps"][0]["status"] = "needs_claude"
        flow.refresh_status(state)
        flow.write_json(run.state_path, state)
        with self.workers(lambda *a, **k: self.fail("must serialize")):
            with self.assertRaises(flow.Invalid):
                flow.concurrent_advance(run, step_id="b")

    def test_declared_outputs_cannot_conflict_in_parallel(self):
        rows = [dict(self.row(sid, "implementation"), access="write", kind="files", outputs=[name])
                for sid, name in (("a", "out.txt"), ("b", "out.txt"))]
        with self.assertRaises(flow.Invalid):
            flow.validate({"steps":rows}, self.cfg, self.workspace)
        rows[1]["outputs"] = ["out.txt/child.txt"]
        with self.assertRaises(flow.Invalid):
            flow.validate({"steps":rows}, self.cfg, self.workspace)

    def historical_config(self):
        old = copy.deepcopy(self.cfg)
        for agent in old["agents"].values():
            agent["models"] = {name:model["levels"] for name, model in agent["models"].items()}
        models = old["agents"]["antigravity"]["models"]
        models.pop("gemini-4-carbon", None)
        models["gemini-4-hydrogen"] = ["low", "medium", "high"]
        models["gemini-pro-orchestrator"] = ["medium"]
        models["gemini-pro-orchestrator-neon"] = ["high"]
        old["routes"]["vfx"].update(model="gemini-pro-orchestrator", level="medium")
        old["routes"]["perf_analysis"]["level"] = "high"
        return old

    def test_old_codex_run_migrates_only_unrelated_agy_defaults(self):
        run = self.run_for([self.row("a")])
        state = flow.read_state(run)
        state.pop("concurrent")
        state["config"] = self.historical_config()
        flow.write_json(run.state_path, state)
        with self.workers(lambda *args, **kwargs: {"status":"success", "summary":"old run resumed"}):
            with flow.lock(run):
                flow.advance(run, state, one_step=True)
        self.assertEqual(flow.read_state(run)["status"], "success")
        self.assertEqual(flow.read_state(run)["config"], self.cfg)

    def test_affected_agy_binding_or_other_config_drift_rejects_migration(self):
        for rows in ([self.row("a", "vfx")], [self.row("a")]):
            run = self.run_for(rows)
            state = flow.read_state(run)
            state["config"] = self.historical_config()
            if rows[0]["route"] != "vfx":
                state["config"]["limits"]["max_calls"]["codex"] += 1
            with self.assertRaises(flow.Invalid):
                flow.compatible_config(state)

    def test_preview_resumes_after_unrelated_route_edits_with_original_bindings(self):
        pinned = dict(self.row("pinned", "image"), agent="codex", model="gpt-6.2-astra", level="high")
        steps = flow.validate({"steps":[self.row("analysis"), pinned]}, self.cfg, self.workspace)
        expected = [flow.binding(self.cfg, step) for step in steps]
        run = flow.new_run(self.cfg, self.workspace, steps, status="planned")
        routes = self.cfg["routes"]
        routes["project_analysis"]["description"] = "Updated planning hint"
        routes["image"] = dict(routes["documentation"])
        routes["review"]["level"] = "xhigh"
        routes["new_route"] = routes.pop("integration")
        with self.workers(lambda *args, **kwargs: {"status":"success", "summary":"done"}):
            result = flow.concurrent_advance(run)
        self.assertEqual(result["status"], "success")
        for step, expected_binding in zip(result["steps"], expected):
            self.assertEqual({key:step[key] for key in expected_binding}, expected_binding)
            self.assertEqual(step["dispatch"], "cli")
        self.assertEqual(flow.read_state(run)["config"], self.cfg)

    def test_removed_route_blocks_preview_before_dispatch(self):
        steps = flow.validate({"steps":[self.row("audit", "review")]}, self.cfg, self.workspace)
        run = flow.new_run(self.cfg, self.workspace, steps, status="planned")
        del self.cfg["routes"]["review"]
        with self.assertRaisesRegex(flow.Invalid, r"audit:.*review.*--plan"):
            flow.concurrent_advance(run, step_id="audit")
        self.assertEqual(flow.read_state(run)["status"], "planned")

    def test_changed_binding_blocks_retry_before_archiving_receipt(self):
        run = self.run_for([self.row("fix_image", "image")])
        with self.workers(lambda *args, **kwargs: {"status":"failed", "summary":"old failure"}):
            flow.concurrent_advance(run, step_id="fix_image")
        old_state = flow.read_state(run)
        retry = dict(flow.saved_spec(old_state), retry=["fix_image"])
        self.cfg["routes"]["image"] = dict(self.cfg["routes"]["documentation"])
        with self.assertRaisesRegex(flow.Invalid, r"fix_image:.*image.*--plan"):
            flow.revise(run, retry)
        self.assertEqual(flow.read_state(run), old_state)
        self.assertTrue(run.result_path("fix_image").is_file())
        self.assertFalse((run.step_dir("fix_image") / "attempts").exists())

    def test_legacy_explicit_effort_must_still_be_available(self):
        step = dict(self.row("effect", "vfx"), agent="antigravity", model="gemini-pro-orchestrator", level="medium")
        with self.assertRaisesRegex(flow.Invalid, r"effect:.*level.*--plan"):
            flow.compatible_config({"config":self.historical_config(), "steps":[step]})

    def test_model_default_annotation_does_not_rebind_a_saved_step(self):
        route = self.cfg["routes"]["review"]
        model = self.cfg["agents"][route["agent"]]["models"][route["model"]]
        model["default"] = route["level"]
        run = self.run_for([self.row("audit", "review")])
        model["default"] = "medium"
        with self.workers(lambda *args, **kwargs: {"status":"success", "summary":"done"}):
            result = flow.concurrent_advance(run, step_id="audit")
        self.assertEqual(result["status"], "success")
        self.assertEqual(result["steps"][0]["level"], route["level"])

    def test_removed_explicit_model_requires_new_preview(self):
        step = dict(self.row("investigate"), agent="antigravity", model="gemini-4-hydrogen", level="high")
        run = self.run_for([step])
        del self.cfg["agents"]["antigravity"]["models"]["gemini-4-hydrogen"]
        with self.assertRaisesRegex(flow.Invalid, r"investigate:.*gemini-4-hydrogen.*--plan"):
            flow.concurrent_advance(run, step_id="investigate")
        self.assertEqual(flow.read_state(run)["steps"][0]["status"], "pending")

    def test_read_write_shared_paths_require_order_only_for_concurrent_runs(self):
        (self.workspace / "shared.txt").write_text("existing input", encoding="utf-8")
        writer = dict(self.row("writer", "implementation"), access="write", kind="files", outputs=["shared.txt"])
        reader = dict(self.row("reader"), refs=["shared.txt"])
        with self.assertRaises(flow.Invalid):
            flow.validate({"steps":[writer, reader]}, self.cfg, self.workspace)
        flow.validate({"steps":[writer, reader]}, self.cfg, self.workspace, concurrent=False)
        reader["needs"] = ["writer"]
        flow.validate({"steps":[writer, reader]}, self.cfg, self.workspace)
        reader["needs"] = []
        writer["needs"] = ["reader"]
        flow.validate({"steps":[writer, reader]}, self.cfg, self.workspace)

    def test_corrupt_revision_cannot_delete_records_of_unknown_steps(self):
        run = self.run_for([self.row("a")])
        replacement = copy.deepcopy(flow.read_state(run))
        replacement["revision_id"] = "test-corrupt-revision"
        ghost = run.path / "steps" / "ghost"
        ghost.mkdir()
        marker = ghost / "marker.txt"
        marker.write_text("preserve", encoding="utf-8")
        for sid in ("ghost", "../ghost"):
            flow.write_json(run.path / "revision.json", {"state":replacement, "resets":{sid:["marker.txt"]}})
            with self.assertRaises(flow.Invalid):
                flow.query_result(run)
            self.assertEqual(marker.read_text(encoding="utf-8"), "preserve")


if __name__ == "__main__":
    unittest.main()
