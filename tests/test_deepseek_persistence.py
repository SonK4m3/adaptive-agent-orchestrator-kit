"""Offline stdio MCP persistence tests with a synthetic worker; no DSH or credentials."""
from __future__ import annotations

import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import tempfile
import threading
import time
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
MCP_SCRIPT = SCRIPTS / "deepseek_mcp.py"

SAFE_ENV_KEYS = (
    "PATH", "PATHEXT", "SYSTEMROOT", "WINDIR", "COMSPEC", "SYSTEMDRIVE",
    "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "TMPDIR",
    "LANG", "LC_ALL", "LC_CTYPE",
)

FAKE_WORKER = r'''import json
import os
from pathlib import Path
import sys
import time
import uuid

MARKERS = Path(__MARKER_DIR__)


def write_json(path, value):
    temporary = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    temporary.write_text(json.dumps(value), encoding="utf-8")
    os.replace(temporary, path)


args = sys.argv
progress = args[args.index("--progress-file") + 1] if "--progress-file" in args else None
sid = "session-fake"
if "--session-id" in args:
    sid = args[args.index("--session-id") + 1]

write_json(MARKERS / ("invoked-" + uuid.uuid4().hex + ".json"), {"pid": os.getpid()})
task = sys.stdin.read()
write_json(MARKERS / "started.json", {"pid": os.getpid(), "task": task})
if progress:
    Path(progress).write_text(
        json.dumps({"event_type": "session", "session_id": sid, "observed_at": "now"}) + "\n",
        encoding="utf-8")

release = MARKERS / "release.flag"
deadline = time.monotonic() + 30.0
while not release.exists() and time.monotonic() < deadline:
    time.sleep(0.02)
if release.exists():
    report = {
        "status": "completed",
        "session_id": sid,
        "final_reason": "completed",
        "answer": "done: " + task,
        "exit_code": 0,
        "failure_layer": None,
        "cleanup_errors": [],
    }
else:
    report = {
        "status": "failed",
        "session_id": sid,
        "final_reason": "marker_timeout",
        "answer": None,
        "exit_code": 1,
        "failure_layer": "wrapper",
        "cleanup_errors": [],
    }
try:
    sys.stdout.write(json.dumps(report, ensure_ascii=True) + "\n")
    sys.stdout.flush()
except (BrokenPipeError, OSError):
    pass
'''


class PersistenceTests(unittest.TestCase):
    def connect(self):
        proc = subprocess.Popen(
            [sys.executable, str(MCP_SCRIPT), "--job-root", str(self.job_root),
             "--worker-script", str(self.worker)],
            cwd=self.source, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            text=True, encoding="utf-8", env=self.env)
        self.addCleanup(self.stop, proc)
        return proc

    @staticmethod
    def stop(proc):
        if proc.poll() is None:
            proc.kill()
        proc.wait(5)
        proc.stdin.close()
        proc.stdout.close()

    def call(self, proc, tool, **arguments):
        request = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                   "params": {"name": "deepseek_task_" + tool, "arguments": arguments}}
        proc.stdin.write(json.dumps(request) + "\n")
        proc.stdin.flush()
        response = queue.Queue()
        threading.Thread(target=lambda: response.put(proc.stdout.readline()), daemon=True).start()
        result = json.loads(response.get(timeout=20))["result"]
        self.assertFalse(result.get("isError"), result)
        return json.loads(result["content"][0]["text"])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="deepseek-persistence-")
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.source = self.root / "source"
        (self.source / "src").mkdir(parents=True)
        (self.source / "src" / "module.py").write_text("original\n", encoding="utf-8")
        self.job_root = self.root / "jobs"
        self.markers = self.root / "markers"
        self.markers.mkdir()
        self.worker = self.root / "fake_worker.py"
        self.worker.write_text(
            FAKE_WORKER.replace("__MARKER_DIR__", repr(str(self.markers))),
            encoding="utf-8",
        )
        self.env = {key: os.environ[key] for key in SAFE_ENV_KEYS if key in os.environ}
        self.env["PYTHONDONTWRITEBYTECODE"] = "1"

    def _run_persistence_scenario(self, stop_mode):
        first = self.connect()
        start = self.call(first, "start", task="persist", input_paths=["src"], timeout_seconds=30)
        self.assertEqual(start["status"], "running")
        task_id = start["task_id"]
        try:
            deadline = time.monotonic() + 10
            while not (self.markers / "started.json").exists():
                self.assertLess(time.monotonic(), deadline)
                time.sleep(0.05)
            if stop_mode == "eof":
                first.stdin.close()
                self.assertEqual(first.wait(10), 0)
            else:
                first.kill()
                first.wait(10)
            second = self.connect()
            self.assertEqual(self.call(second, "status", task_id=task_id)["status"], "running")
        finally:
            (self.markers / "release.flag").touch()
        state = self.call(second, "wait", task_id=task_id, wait_seconds=10)
        self.assertEqual((state["task_id"], state["attempt"], state["status"]),
                         (task_id, 1, "completed"))
        result = self.call(second, "result", task_id=task_id)
        self.assertEqual(result["answer"], "done: persist")
        self.assertEqual(result["session_id"], "session-fake")
        self.assertEqual(result["cleanup_errors"], [])
        self.assertEqual(len(list(self.markers.glob("invoked-*.json"))), 1)

    def test_closing_stdin_keeps_worker_alive_across_restart(self):
        self._run_persistence_scenario("eof")

    def test_killing_mcp_keeps_worker_alive_across_restart(self):
        self._run_persistence_scenario("killed")


if __name__ == "__main__":
    unittest.main()
