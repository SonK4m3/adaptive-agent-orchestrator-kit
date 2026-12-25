"""Offline MCP lifecycle tests with a synthetic worker; no model usage."""
from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch
import subprocess
import sys
import tempfile
import time
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
from deepseek_jobs import JobStore, JobStoreError
from deepseek_mcp import BridgeError, JobManager, PersistentManager, handle_rpc


FAKE_WORKER = r'''import json, pathlib, sys, time
from pathlib import Path
args = sys.argv
progress = Path(args[args.index("--progress-file") + 1])
sid = "session-fake"
if "--session-id" in args:
    sid = args[args.index("--session-id") + 1]
task = sys.stdin.read()
if task == "no-key":
    print(json.dumps({"status":"failed","failure_layer":"dsh","session_id":sid,
                      "final_reason":"missing_credential","job_failed":True,"cleanup_errors":[]}))
    sys.exit(1)
if task == "silent":
    print(json.dumps({"status":"timeout","failure_layer":"wrapper","cleanup_errors":[]}))
    sys.exit()
if task == "switch": sid = "wrong-session"
progress.write_text(json.dumps({"event_type":"session","session_id":sid,"observed_at":"now"})+"\n", encoding="utf-8")
if task == "sleep":
    time.sleep(20)
root = Path.cwd()
target = root / "src" / "module.py"
target.parent.mkdir(parents=True, exist_ok=True)
target.write_text(target.read_text(encoding="utf-8") + "# " + task + "\n", encoding="utf-8")
(root / "new.txt").write_text("created", encoding="utf-8")
print(json.dumps({"status":"timeout" if task == "timeout" else "completed","session_id":sid,"final_reason":"completed","answer":"done: "+task,"exit_code":124 if task == "timeout" else 0,"failure_layer":"wrapper" if task == "timeout" else None,"cleanup_errors":[]}))
'''


class DeepSeekMcpTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.source = root / "source"
        self.source.mkdir()
        (self.source / "src").mkdir()
        (self.source / "src/module.py").write_text("original\n", encoding="utf-8")
        (self.source / ".env").write_text("SECRET_SENTINEL\n", encoding="utf-8")
        (self.source / ".git").mkdir()
        (self.source / ".git/config").write_text("git-private", encoding="utf-8")
        (self.source / ".codex").mkdir()
        (self.source / ".codex/config.toml").write_text("private config", encoding="utf-8")
        (self.source / ".ssh").mkdir()
        (self.source / ".ssh/id_ed25519").write_text("private key sentinel", encoding="utf-8")
        self.root = root / "jobs"
        self.worker = root / "fake_worker.py"
        self.worker.write_text(FAKE_WORKER, encoding="utf-8")
        self.manager = JobManager(JobStore(self.root), self.worker, workspace_root=self.source)
        self.addCleanup(self.manager.close)

    def wait_terminal(self, task_id):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            state = self.manager.status(task_id)
            if state["status"] != "running":
                return state
            time.sleep(0.02)
        self.fail("worker did not reach a terminal status")

    def test_async_start_isolated_workspace_patch_and_followup(self):
        state = self.manager.start(task="first", input_paths=["src"], workspace=str(self.source),
                                   permission_mode="workspace-write", timeout_seconds=30)
        self.assertEqual(state["status"], "running")
        task_id = state["task_id"]
        self.wait_terminal(task_id)
        result = self.manager.result(task_id)
        self.assertEqual(result["answer"], "done: first")
        self.assertEqual(result["session_id"], "session-fake")
        self.assertIn("src/module.py", result["changed_paths"])
        self.assertIn("new.txt", result["changed_paths"])
        self.assertEqual((self.source / "src/module.py").read_text(encoding="utf-8"), "original\n")
        record = self.manager.store.get(task_id)
        self.assertEqual(record["last_progress"], "session")
        copied = self.root / task_id / "workspace"
        self.assertFalse((copied / ".env").exists())
        self.assertFalse((copied / ".git").exists())
        self.assertFalse((copied / ".codex").exists())
        self.assertEqual(record["requested_permission_mode"], "workspace-write")

        with self.assertRaisesRegex(BridgeError, "must match the original request"):
            self.manager.start(task_id=task_id, task="followup", input_paths=["src"],
                               workspace=str(self.source), permission_mode="read-only",
                               timeout_seconds=30, session_id="session-fake")
        next_state = self.manager.start(task_id=task_id, task="followup", input_paths=["src"],
                                        workspace=str(self.source), permission_mode="workspace-write",
                                        timeout_seconds=30, session_id="session-fake")
        self.assertEqual(next_state["attempt"], 2)
        self.wait_terminal(task_id)
        self.assertEqual(self.manager.result(task_id)["answer"], "done: followup")
        reloaded = JobManager(JobStore(self.root), self.worker, workspace_root=self.source)
        self.addCleanup(reloaded.close)
        self.assertEqual(reloaded.status(task_id)["status"], "completed")
        self.assertEqual(reloaded.result(task_id)["session_id"], "session-fake")

    def test_auth_failure_keeps_dsh_cause(self):
        task_id = self.budgeted(first="no-key")
        result = self.manager.result(task_id)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["failure_layer"], "dsh")
        self.assertEqual(result["final_reason"], "missing_credential")
        self.assertFalse(result.get("answer"))
        with self.assertRaises(BridgeError):
            self.manager.call("deepseek_task_followup", dict(task_id=task_id, task="retry",
                              checkpoint_id="cp2", expected_attempt=1, partial_reviewed=True))
        self.assertEqual(self.manager.status(task_id)["attempt"], 1)

    def test_direct_excluded_paths_are_rejected(self):
        with self.assertRaisesRegex(BridgeError, "excluded or sensitive"):
            self.manager.start(task="inspect", input_paths=[".git/config"], workspace=str(self.source))
        with self.assertRaisesRegex(BridgeError, "excluded or sensitive"):
            self.manager.start(task="inspect", input_paths=[".codex/config.toml"], workspace=str(self.source))
        with self.assertRaisesRegex(BridgeError, "excluded or sensitive"):
            self.manager.start(task="inspect", input_paths=[".env"], workspace=str(self.source))
        with self.assertRaisesRegex(BridgeError, "excluded or sensitive"):
            self.manager.start(task="inspect", input_paths=[".ssh/id_ed25519"], workspace=str(self.source))

    def test_json_rpc_initialize_tools_and_errors(self):
        init = handle_rpc(self.manager, {"jsonrpc":"2.0","id":1,"method":"initialize",
                                        "params":{"protocolVersion":"2025-03-26"}})
        self.assertEqual(init["result"]["serverInfo"]["name"], "adaptive-agent-orchestrator-deepseek")
        listed = handle_rpc(self.manager, {"jsonrpc":"2.0","id":2,"method":"tools/list"})
        names = {tool["name"] for tool in listed["result"]["tools"]}
        self.assertEqual(len(names), 7)
        bad = handle_rpc(self.manager, {"jsonrpc":"2.0","id":3,"method":"tools/call",
                                        "params":{"name":"deepseek_task_status","arguments":{}}})
        self.assertTrue(bad["result"]["isError"])
        self.assertNotIn("Traceback", bad["result"]["content"][0]["text"])
        malformed = handle_rpc(self.manager, {"jsonrpc":"2.0","id":4,"method":"tools/list","params":[]})
        self.assertEqual(malformed["error"]["code"], -32602)

    def test_stdio_mcp_full_start_wait_result_round_trip(self):
        requests = [
            {"jsonrpc":"2.0","id":1,"method":"initialize",
             "params":{"protocolVersion":"2025-03-26","capabilities":{},"clientInfo":{"name":"test","version":"1"}}},
            {"jsonrpc":"2.0","method":"notifications/initialized"},
            {"jsonrpc":"2.0","id":2,"method":"tools/call","params":{"name":"deepseek_task_start","arguments":{"task":"stdio","input_paths":["src"],"workspace":str(self.source)}}},
        ]
        # Resolve the returned task ID in a second process request. The JSON-RPC
        # server remains alive until stdin closes, so the short worker can settle.
        first = subprocess.Popen([sys.executable, str(SCRIPTS / "deepseek_mcp.py"),
                                  "--job-root", str(self.root), "--worker-script", str(self.worker)],
                                 cwd=self.source, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                 text=True, encoding="utf-8")
        try:
            for request in requests:
                first.stdin.write(json.dumps(request) + "\n")
            first.stdin.flush()
            init_line = first.stdout.readline()
            start_line = first.stdout.readline()
            self.assertTrue(init_line and start_line)
            start = json.loads(start_line)["result"]["content"][0]["text"]
            task_id = json.loads(start)["task_id"]
            first.stdin.write(json.dumps({"jsonrpc":"2.0","id":3,"method":"tools/call",
                                          "params":{"name":"deepseek_task_wait","arguments":{"task_id":task_id,"wait_seconds":5}}}) + "\n")
            first.stdin.write(json.dumps({"jsonrpc":"2.0","id":4,"method":"tools/call",
                                          "params":{"name":"deepseek_task_result","arguments":{"task_id":task_id}}}) + "\n")
            first.stdin.flush()
            wait_result = json.loads(first.stdout.readline())["result"]["content"][0]["text"]
            result = json.loads(first.stdout.readline())["result"]["content"][0]["text"]
            self.assertEqual(json.loads(wait_result)["status"], "completed")
            self.assertEqual(json.loads(result)["answer"], "done: stdio")
        finally:
            first.stdin.close()
            first.wait(timeout=8)
            first.stdout.close()
            first.stderr.close()

    def test_progress_and_result_do_not_include_raw_prompt_in_job_ledger(self):
        secret_prompt = "PRIVATE_TASK_TEXT_DO_NOT_PERSIST"
        state = self.manager.start(task=secret_prompt, input_paths=["src"], workspace=str(self.source))
        self.wait_terminal(state["task_id"])
        raw_record = (self.root / f"{state['task_id']}.json").read_text(encoding="utf-8")
        self.assertNotIn(secret_prompt, raw_record)
        self.assertIn("session-fake", raw_record)

    def test_cancel_stops_owned_worker(self):
        state = self.manager.start(task="sleep", input_paths=["src"], workspace=str(self.source), timeout_seconds=30)
        cancelled = self.manager.cancel(state["task_id"])
        self.assertNotEqual(cancelled["status"], "running")
        self.assertFalse(self.manager.active)

    def test_peer_cannot_recover_or_claim_live_attempt(self):
        task_id = self.manager.start(task="sleep", input_paths=["src"])["task_id"]
        peer = JobManager(JobStore(self.root), self.worker, workspace_root=self.source)
        self.addCleanup(peer.close)
        self.assertEqual(peer.status(task_id)["status"], "running")
        with self.assertRaisesRegex(BridgeError, "locked"):
            peer.start(task_id=task_id, task="duplicate", input_paths=["src"])
        code = "from deepseek_mcp import claim_attempt; from pathlib import Path; import sys; claim_attempt(Path(sys.argv[1]), sys.argv[2])"
        other = subprocess.run([sys.executable, "-c", code, str(self.root), task_id],
                               cwd=SCRIPTS, capture_output=True, timeout=10)
        self.assertNotEqual(other.returncode, 0)
        self.assertIn(b"attempt is locked", other.stderr)
        self.manager.cancel(task_id)

    def test_other_workspace_cannot_read_or_modify_job(self):
        task_id = self.manager.start(task="first", input_paths=["src"])["task_id"]
        self.wait_terminal(task_id)
        peer = JobManager(JobStore(self.root), self.worker, workspace_root=self.source.parent)
        self.addCleanup(peer.close)
        self.assertEqual(peer.list(), [])
        for operation in (peer.status, peer.wait, peer.result, peer.cancel):
            with self.assertRaises(JobStoreError):
                operation(task_id)
        with self.assertRaises(JobStoreError):
            peer.call("deepseek_task_followup", dict(task_id=task_id, task="again"))
        with self.assertRaises(BridgeError):
            peer.start(task="wrong", workspace=str(self.source), input_paths=["src"])

    def test_timeout_requires_review_and_clean_shutdown(self):
        task_id = self.manager.start(task="timeout", input_paths=["src"])["task_id"]
        state = self.wait_terminal(task_id)
        args = dict(task_id=task_id, task="finish", input_paths=["src"])
        with self.assertRaisesRegex(BridgeError, "partial_reviewed"):
            self.manager.start(**args)
        path = Path(state["result_path"])
        report = json.loads(path.read_text())
        path.write_text(json.dumps(dict(report, cleanup_errors=["guard_failed"])))
        with self.assertRaisesRegex(BridgeError, "clean shutdown"):
            self.manager.start(**args, partial_reviewed=True)
        path.write_text(json.dumps(report))
        self.manager.start(**args, partial_reviewed=True)
        self.assertEqual(self.wait_terminal(task_id)["status"], "completed")

    def test_persistent_cancel_and_capacity_survive_reconnect(self):
        def connect():
            return PersistentManager(JobStore(self.root), self.worker, max_concurrent=1,
                                     workspace_root=self.source)
        client = connect()
        task_id = client.start(task="sleep", input_paths=["src"], workspace=".")["task_id"]
        client.close()
        peer = connect()
        try:
            state = peer.wait(task_id, 1)
            self.assertEqual(state["status"], "running")
            if sys.platform == "win32":
                # A live supervisor (including a venv launcher) must not lock the
                # original checkout after the worker has received its snapshot.
                moved = self.source.with_name("renamed-source")
                self.source.rename(moved)
                moved.rename(self.source)
            self.assertIsNotNone(state["heartbeat_age_seconds"])
            with self.assertRaisesRegex(BridgeError, "concurrency limit"):
                peer.start(task="duplicate", input_paths=["src"])
        finally:
            stopped = peer.cancel(task_id)
            peer.close()
        self.assertEqual(stopped["status"], "cancelled")

    def budgeted(self, first="first", attempts=3):
        args = dict(task=first, input_paths=["src"], checkpoint_id="cp1",
                    total_seconds=3600, max_attempts=attempts)
        task_id = self.manager.call("deepseek_task_start", args)["task_id"]
        self.wait_terminal(task_id)
        return task_id

    def test_long_task_review_replay_session_and_budget(self):
        task_id = self.budgeted(first="timeout", attempts=2)
        previous = self.manager.result(task_id)
        self.assertEqual(previous["status"], "timed_out")
        old_patch = Path(previous["patch_path"]).read_bytes()
        args = dict(task_id=task_id, task="finish", checkpoint_id="cp2",
                    partial_reviewed=True, expected_attempt=1)
        for replacement in (dict(partial_reviewed=False), dict(expected_attempt=0),
                            dict(expected_attempt=True), dict(checkpoint_id="cp1"),
                            dict(max_attempts=12), dict(checkpoint_id=None)):
            with self.assertRaises((BridgeError, JobStoreError)):
                self.manager.call("deepseek_task_followup", args | replacement)
        peer = PersistentManager(JobStore(self.root), self.worker, workspace_root=self.source)
        peer.call("deepseek_task_followup", args)
        self.assertEqual(peer.wait(task_id, 8)["status"], "completed")
        result = peer.result(task_id)
        self.assertEqual(result["budget"]["remaining_attempts"], 0)
        self.assertEqual(result["session_id"], previous["session_id"])
        self.assertEqual(result["history"][0]["checkpoint_id"], "cp1")
        self.assertEqual(Path(result["history"][0]["patch_path"]).read_bytes(), old_patch)
        self.assertNotEqual(result["patch_path"], previous["patch_path"])
        with self.assertRaisesRegex(BridgeError, "stale"):
            peer.call("deepseek_task_followup", args)
        with self.assertRaisesRegex(BridgeError, "exhausted"):
            peer.call("deepseek_task_followup", args | dict(expected_attempt=2, checkpoint_id="cp3"))
        self.assertEqual(peer.status(task_id)["attempt"], 2)

    def test_remaining_wall_time_includes_review_and_never_resets(self):
        task_id = self.budgeted()
        start = self.manager.status(task_id)["budget"]["started_at"]
        args = dict(task_id=task_id, task="finish", checkpoint_id="cp2",
                    partial_reviewed=True, expected_attempt=1)
        with patch("deepseek_jobs.time.time", return_value=start + 3540):
            self.manager.call("deepseek_task_followup", args)
            self.wait_terminal(task_id)
            self.assertEqual(self.manager.result(task_id)["timeout_seconds"], 60)
        for instant in (start + 3600, start - 1):
            with patch("deepseek_jobs.time.time", return_value=instant):
                with self.assertRaisesRegex(BridgeError, "budget exhausted"):
                    self.manager.call("deepseek_task_followup", args | dict(expected_attempt=2, checkpoint_id="cp3"))
        self.assertEqual(self.manager.status(task_id)["attempt"], 2)

    def test_lean_and_tracking_admission(self):
        start = "deepseek_task_start"
        args = dict(task="read", input_paths=["src"], context_mode="lean")
        for extra in (dict(permission_mode="workspace-write"), dict(context_mode="bogus"),
                      dict(usage_run_id="bad"), dict(total_seconds=1800, max_attempts=2, checkpoint_id="x")):
            with self.assertRaises(BridgeError):
                self.manager.call(start, args | extra)
        receipt = self.manager.call(start, args | dict(usage_run_id="a"*32))
        self.assertFalse(receipt["usage_linked"])
        self.assertEqual(self.wait_terminal(receipt["task_id"])["status"], "completed")

    def test_timeout_before_first_event_preserves_cause(self):
        task_id = self.budgeted(first="silent")
        self.assertEqual(self.manager.status(task_id)["status"], "timed_out")
        self.assertEqual(self.manager.result(task_id)["failure_layer"], "wrapper")
        with self.assertRaises(BridgeError):
            self.manager.call("deepseek_task_followup", dict(task_id=task_id, task="next",
                              checkpoint_id="cp2", expected_attempt=1, partial_reviewed=True))

    def test_unexpected_session_stops_chain(self):
        task_id = self.budgeted()
        args = dict(task_id=task_id, task="switch", checkpoint_id="cp2",
                    partial_reviewed=True, expected_attempt=1)
        self.manager.call("deepseek_task_followup", args)
        self.assertEqual(self.wait_terminal(task_id)["status"], "failed")
        self.assertEqual(self.manager.result(task_id)["failure_layer"], "protocol")
        with self.assertRaisesRegex(BridgeError, "stopped"):
            self.manager.call("deepseek_task_followup", args | dict(expected_attempt=2, checkpoint_id="cp3"))

    def test_six_checkpoints_share_one_hour_and_keep_evidence(self):
        task_id = self.budgeted(attempts=7)
        start = self.manager.status(task_id)["budget"]["started_at"]
        for attempt in range(2, 7):
            with patch("deepseek_jobs.time.time", return_value=start + 600 * (attempt - 1)):
                self.manager.call("deepseek_task_followup", dict(
                    task_id=task_id, task=f"step {attempt}", checkpoint_id=f"cp{attempt}",
                    expected_attempt=attempt - 1, partial_reviewed=True))
                self.assertEqual(self.wait_terminal(task_id)["status"], "completed")
                result = self.manager.result(task_id)
                self.assertEqual(result["budget"]["remaining_seconds"], 3600 - 600 * (attempt - 1))
                self.assertEqual(result["timeout_seconds"], 600)
        self.assertEqual(len(result["history"]), 5)
        for item in result["history"]:
            evidence = json.loads(Path(item["result_path"]).read_text())
            self.assertEqual(evidence["checkpoint_id"], item["checkpoint_id"])
            self.assertEqual(evidence["session_id"], result["session_id"])
        with patch("deepseek_jobs.time.time", return_value=start + 3600):
            with self.assertRaisesRegex(BridgeError, "exhausted"):
                self.manager.call("deepseek_task_followup", dict(
                    task_id=task_id, task="late", checkpoint_id="cp7",
                    expected_attempt=6, partial_reviewed=True))

    def test_invalid_budget_never_spawns(self):
        args = dict(task="small", input_paths=["src"], total_seconds=1800,
                    max_attempts=4, checkpoint_id="first")
        for override in (dict(max_attempts=13), dict(max_attempts=None),
                         dict(total_seconds=3601), dict(total_seconds=600),
                         dict(checkpoint_id="../bad"), dict(timeout_seconds=601)):
            with self.assertRaises(BridgeError):
                self.manager.call("deepseek_task_start", args | override)
        self.assertEqual(self.manager.list(), [])

    def test_worker_timeout_maps_to_durable_timed_out_state(self):
        state = self.manager.start(task="timeout", input_paths=["src"], workspace=str(self.source))
        terminal = self.wait_terminal(state["task_id"])
        self.assertEqual(terminal["status"], "timed_out")
        self.assertEqual(self.manager.result(state["task_id"])["status"], "timed_out")


if __name__ == "__main__":
    unittest.main()
