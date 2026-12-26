"""Local asynchronous MCP bridge for bounded DeepSeek Harness jobs."""
from __future__ import annotations

from contextlib import ExitStack
import difflib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import shutil
import sqlite3
import re
import subprocess
import sys
import threading
import time
import zipfile

from deepseek_jobs import LABEL_RE, remaining_seconds, JobStore, JobStoreError, default_job_root, read_progress_file
from deepseek_worker import child_environment
from process_guard import spawn_process

MAX_TASK_BYTES = 512 * 1024
MAX_RPC_LINE_BYTES = MAX_TASK_BYTES * 4 + 64 * 1024
MAX_INPUT_FILES = 5000
MAX_INPUT_BYTES = 64 * 1024 * 1024
MAX_OUTPUT_FILES = 5000
MAX_OUTPUT_BYTES = 64 * 1024 * 1024
MAX_TEXT_DIFF_BYTES = 2 * 1024 * 1024
MAX_OUTPUT_PATH_LENGTH = 512
MAX_RETURN_PATHS = 100
MAX_CONCURRENT = 3
MAX_TIMEOUT_SECONDS = 600
MAX_WAIT_SECONDS = 30
MAX_RETURN_TEXT = 32 * 1024
IGNORED_DIRS = frozenset({".git", ".codex", "node_modules", ".venv", "venv", "__pycache__",
                          ".pytest_cache", ".mypy_cache", ".ruff_cache", "dist", "build",
                          "coverage", ".next", "target", ".ssh", ".aws", ".azure",
                          ".gnupg", ".kube", ".npm", ".cache"})
SENSITIVE_NAMES = frozenset({".npmrc", ".netrc", ".pypirc", "credentials.json", "auth.json",
                             "id_rsa", "id_ed25519", "known_hosts"})


class BridgeError(ValueError):
    """A safe, user-actionable bridge error."""


def _is_sensitive(name: str) -> bool:
    lower = name.lower()
    return lower.startswith(".env") or lower in SENSITIVE_NAMES


def _safe_copy_inputs(source: Path, input_paths: list[str], destination: Path) -> tuple[int, int]:
    total_bytes = total_files = 0
    source = source.resolve(strict=True)
    destination.mkdir(parents=True, exist_ok=False)

    def copy_file(src: Path, rel: Path) -> None:
        nonlocal total_bytes, total_files
        if _is_sensitive(src.name) or src.is_symlink():
            return
        if not src.is_file():
            return
        size = src.stat().st_size
        if size > MAX_INPUT_BYTES or total_bytes + size > MAX_INPUT_BYTES:
            raise BridgeError("selected inputs exceed the 64 MiB limit")
        if total_files + 1 > MAX_INPUT_FILES:
            raise BridgeError("selected inputs exceed the file-count limit")
        target = destination / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, target)
        total_bytes += size
        total_files += 1

    for raw in input_paths:
        rel = PurePosixPath(raw)
        if any(part in IGNORED_DIRS or _is_sensitive(part) for part in rel.parts):
            raise BridgeError("selected input includes an excluded or sensitive path")
        src = source.joinpath(*rel.parts)
        cursor = source
        has_symlink_parent = False
        for part in rel.parts:
            cursor = cursor / part
            has_symlink_parent = has_symlink_parent or cursor.is_symlink()
        if has_symlink_parent:
            raise BridgeError("selected input symlinks are not accepted")
        if src.is_symlink():
            raise BridgeError("selected input symlinks are not accepted")
        try:
            resolved = src.resolve(strict=True)
            resolved.relative_to(source)
        except (OSError, ValueError) as exc:
            raise BridgeError("selected input is missing or resolves outside the workspace") from exc
        if resolved.is_file():
            copy_file(resolved, rel)
        elif resolved.is_dir():
            for current, dirs, files in os.walk(resolved, followlinks=False):
                current_path = Path(current)
                dirs[:] = [name for name in dirs if name not in IGNORED_DIRS
                           and not (current_path / name).is_symlink()]
                for name in sorted(files):
                    file_path = current_path / name
                    if file_path.is_symlink() or _is_sensitive(name):
                        continue
                    copy_file(file_path, file_path.relative_to(source))
        else:
            raise BridgeError("selected input must be a regular file or directory")
    return total_files, total_bytes


def _tree_files(root: Path) -> dict[str, Path]:
    files = {}
    total_bytes = 0
    for current, dirs, names in os.walk(root, followlinks=False):
        current_path = Path(current)
        dirs[:] = [name for name in dirs if name not in IGNORED_DIRS
                   and not (current_path / name).is_symlink()]
        for name in names:
            path = current_path / name
            if path.is_symlink() or _is_sensitive(name):
                continue
            rel = path.relative_to(root).as_posix()
            pure = PurePosixPath(rel)
            windows = PureWindowsPath(rel)
            if ("\\" in rel or pure.is_absolute() or windows.is_absolute() or windows.drive
                    or len(rel) > MAX_OUTPUT_PATH_LENGTH
                    or any(part in {"", ".", ".."} for part in pure.parts)):
                continue
            if len(files) >= MAX_OUTPUT_FILES:
                raise BridgeError("workspace output exceeds the file-count limit")
            total_bytes += path.stat().st_size
            if total_bytes > MAX_OUTPUT_BYTES:
                raise BridgeError("workspace output exceeds the 64 MiB limit")
            files[rel] = path
    return files


def _write_artifacts(job_dir: Path, attempt: int, report: dict, wrapper_stdout: bytes) -> tuple[Path, Path, Path, list[str]]:
    baseline = job_dir / "baseline"
    workspace = job_dir / "workspace"
    before = _tree_files(baseline)
    after = _tree_files(workspace)
    changed = []
    binary = []
    diff_parts = []
    output_files = []
    changed_bytes = 0
    names = sorted(set(before) | set(after))
    output_dir = job_dir / "artifacts" / f"attempt-{attempt}"
    output_dir.mkdir(parents=True, exist_ok=False)
    file_dir = output_dir / "files"
    file_dir.mkdir()
    for name in names:
        old = before.get(name).read_bytes() if name in before else None
        new = after.get(name).read_bytes() if name in after else None
        if old == new:
            continue
        changed.append(name)
        changed_bytes += len(old or b"") + len(new or b"")
        if changed_bytes > MAX_OUTPUT_BYTES:
            raise BridgeError("changed files exceed the 64 MiB artifact limit")
        if new is not None:
            output_path = file_dir / Path(name)
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_bytes(new)
            output_files.append((name, output_path))
        try:
            old_text = (old or b"").decode("utf-8")
            new_text = (new or b"").decode("utf-8")
        except UnicodeDecodeError:
            binary.append(name)
            continue
        if len(old_text.encode("utf-8")) + len(new_text.encode("utf-8")) > MAX_TEXT_DIFF_BYTES:
            binary.append(name)
            continue
        diff_parts.extend(difflib.unified_diff(
            old_text.splitlines(keepends=True), new_text.splitlines(keepends=True),
            fromfile=f"a/{name}" if old is not None else "/dev/null",
            tofile=f"b/{name}" if new is not None else "/dev/null", lineterm="\n"))
    patch_path = output_dir / "changes.patch"
    patch_path.write_text("".join(diff_parts), encoding="utf-8", newline="\n")
    outputs_zip = output_dir / "changed-files.zip"
    with zipfile.ZipFile(outputs_zip, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, path in output_files:
            archive.write(path, name)
    result = {
        "schema": 1,
        "status": "timed_out" if report.get("status") == "timeout" else report.get("status", "unknown"),
        "failure_layer": report.get("failure_layer"),
        "exit_code": report.get("exit_code"),
        "elapsed_ms": report.get("elapsed_ms"),
        "session_id": report.get("session_id"),
        "final_reason": report.get("final_reason"),
        "cleanup_errors": report.get("cleanup_errors", []),
        "changed_paths": changed,
        "binary_paths_without_text_diff": binary,
        "usage": report.get("usage"),
        "answer": report.get("answer"),
        "wrapper_report_observed": bool(wrapper_stdout),
    }
    result_path = output_dir / "result.json"
    result_path.write_text(json.dumps(result, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
    return result_path, patch_path, outputs_zip, changed


def _pid_active(pid: int | None) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name != "nt":
        try:
            os.killpg(pid, 0)
            return True
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
    import ctypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [ctypes.c_ulong, ctypes.c_int, ctypes.c_ulong]
    kernel.OpenProcess.restype = ctypes.c_void_p
    kernel.GetExitCodeProcess.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_ulong)]
    kernel.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return ctypes.get_last_error() != 87
    try:
        code = ctypes.c_ulong()
        return not kernel.GetExitCodeProcess(handle, ctypes.byref(code)) or code.value == 259
    finally:
        kernel.CloseHandle(handle)


TOOL_DEFINITIONS = [
    {"name": "deepseek_task_start", "description": "Start a bounded DSH task asynchronously in an isolated workspace and return its task ID.",
     "inputSchema": {"type": "object", "properties": {
         "task": {"type": "string", "minLength": 1},
         "input_paths": {"type": "array", "items": {"type": "string"}, "maxItems": 256},
         "workspace": {"type": "string"},
         "usage_run_id": {"type": "string", "pattern": "^[a-f0-9]{32}$"},
         "context_mode": {"type": "string", "enum": ["default", "lean"]},
         "permission_mode": {"type": "string", "enum": ["read-only", "workspace-write"]},
         "timeout_seconds": {"type": "integer", "minimum": 1, "maximum": MAX_TIMEOUT_SECONDS},
         "total_seconds": {"type": "integer", "minimum": 601, "maximum": 3600},
         "max_attempts": {"type": "integer", "minimum": 2, "maximum": 12},
         "checkpoint_id": {"type": "string"}}, "required": ["task", "input_paths"], "additionalProperties": False}},
    {"name": "deepseek_task_status", "description": "Read durable status and last sanitized progress for a DSH task.",
     "inputSchema": {"type": "object", "properties": {"task_id": {"type": "string"}}, "required": ["task_id"]}},
    {"name": "deepseek_task_list", "description": "List recent DSH task IDs and bounded lifecycle summaries.",
     "inputSchema": {"type": "object", "properties": {"limit": {"type": "integer", "minimum": 1, "maximum": 100}}, "additionalProperties": False}},
    {"name": "deepseek_task_wait", "description": "Wait for a task to settle, up to 30 seconds, then return its current state.",
     "inputSchema": {"type": "object", "properties": {"task_id": {"type": "string"}, "wait_seconds": {"type": "integer", "minimum": 0, "maximum": MAX_WAIT_SECONDS}}, "required": ["task_id"]}},
    {"name": "deepseek_task_followup", "description": "Continue a stopped task's persisted DSH session with a new, focused prompt.",
     "inputSchema": {"type": "object", "properties": {
         "task_id": {"type": "string"}, "task": {"type": "string", "minLength": 1},
         "expected_attempt": {"type": "integer", "minimum": 1},
         "partial_reviewed": {"type": "boolean"},
         "checkpoint_id": {"type": "string"}, "permission_mode": {"type": "string", "enum": ["read-only", "workspace-write"]},
         "timeout_seconds": {"type": "integer", "minimum": 1, "maximum": MAX_TIMEOUT_SECONDS}},
         "required": ["task_id", "task"], "additionalProperties": False}},
    {"name": "deepseek_task_result", "description": "Read a bounded final answer and artifact paths; patches are never applied automatically.",
     "inputSchema": {"type": "object", "properties": {"task_id": {"type": "string"}}, "required": ["task_id"]}},
    {"name": "deepseek_task_cancel", "description": "Cancel an active bridge-owned task process tree.",
     "inputSchema": {"type": "object", "properties": {"task_id": {"type": "string"}}, "required": ["task_id"]}},
]


def claim_attempt(root: Path, task_id: str):
    """Hold an OS lock for one attempt. Process exit releases it automatically."""
    handle = (root / (task_id + ".lock")).open("a+b")
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        handle.close()
        raise BridgeError("attempt is locked by another owner or lock unavailable") from exc
    return handle


class ActiveJob:
    def __init__(self, proc, guard, done: threading.Event, cancelled: threading.Event):
        self.proc = proc
        self.guard = guard
        self.done = done
        self.cancelled = cancelled
        self.thread = None


class JobManager:
    def __init__(self, store: JobStore, worker_script: Path, max_concurrent: int = MAX_CONCURRENT, *,
                 workspace_root: Path | None = None):
        self.workspace_root = (workspace_root or Path.cwd()).resolve(strict=True)
        self.store = store
        self.worker_script = worker_script.resolve(strict=True)
        self.max_concurrent = max(1, min(MAX_CONCURRENT, max_concurrent))
        self.active: dict[str, ActiveJob] = {}
        self.lock = threading.RLock()
        self._recover_interrupted()

    def _record(self, task_id: str) -> dict:
        record = self.store.get(task_id)
        if Path(record["source_workspace"]) != self.workspace_root:
            raise JobStoreError("job not found")
        return record

    def _job_dir(self, task_id: str) -> Path:
        return self.store.root / task_id

    def _progress_path(self, task_id: str, attempt: int) -> Path:
        return self._job_dir(task_id) / f"progress-{attempt}.jsonl"

    def _sync_progress(self, task_id: str) -> dict:
        with self.lock:
            record = self._record(task_id)
            if task_id not in self.active or record["status"] != "running":
                return record
            rows = read_progress_file(self._progress_path(task_id, record["attempt"]))
            return self.store.ingest_progress(task_id, rows) if rows else record

    @staticmethod
    def _public(record: dict, *, process_active: bool | None = None) -> dict:
        result = {key: record.get(key) for key in (
            "task_id", "status", "created_at", "updated_at",
            "requested_permission_mode", "attempt", "session_id", "last_progress",
            "checkpoint_id", "failure_layer", "final_reason", "exit_code", "result_path", "patch_path")}
        if "budget" in record:
            budget = record["budget"]
            result["budget"] = dict(budget, remaining_seconds=remaining_seconds(record),
                                    remaining_attempts=budget["max_attempts"] - record["attempt"])
        if "heartbeat_age_seconds" in record:
            result["heartbeat_age_seconds"] = record["heartbeat_age_seconds"]
        result["input_count"] = len(record.get("input_paths", []))
        if process_active is not None:
            result["previous_process_may_be_active"] = process_active
        return result

    def _recover_interrupted(self) -> None:
        for record in self.store.list(limit=1000):
            if record["status"] != "running" or Path(record["source_workspace"]) != self.workspace_root:
                continue
            self._recover_one(record["task_id"])

    def _recover_one(self, task_id):
        try:
            lease = claim_attempt(self.store.root, task_id)
        except BridgeError:
            return
        with lease:
            current = self._record(task_id)
            if current["status"] == "running" and not _pid_active(current["process_id"]):
                self.store.update(task_id, status="unknown", failure_layer="mcp")

    def _active_count(self) -> int:
        return sum(not job.done.is_set() for job in self.active.values())

    def start(self, *, task: str, input_paths: list[str], workspace: str | None = None,
              permission_mode: str = "read-only", timeout_seconds: int = 600,
              checkpoint_id: str | None = None, task_id: str | None = None,
              session_id: str | None = None, partial_reviewed: bool = False,
              total_seconds=None, max_attempts=None, expected_attempt=None, context_mode="default") -> dict:
        if not isinstance(task, str) or not task.strip() or len(task.encode("utf-8")) > MAX_TASK_BYTES:
            raise BridgeError("task must be non-empty UTF-8 text within the 512 KiB limit")
        if context_mode not in ("default", "lean") or (context_mode == "lean" and
                (permission_mode != "read-only" or session_id or task_id or total_seconds is not None)):
            raise BridgeError("lean requires a fresh single read-only attempt")
        if type(timeout_seconds) is not int or not 1 <= timeout_seconds <= MAX_TIMEOUT_SECONDS:
            raise BridgeError("timeout_seconds must be between 1 and 600")
        if permission_mode not in {"read-only", "workspace-write"}:
            raise BridgeError("unsupported permission mode")
        if total_seconds is not None or max_attempts is not None:
            if (task_id is not None or type(total_seconds) is not int or not 601 <= total_seconds <= 3600
                    or type(max_attempts) is not int or not 2 <= max_attempts <= 12
                    or not isinstance(checkpoint_id, str) or not LABEL_RE.fullmatch(checkpoint_id)):
                raise BridgeError("start requires total_seconds 601..3600, max_attempts 2..12 and checkpoint_id")
        source = (self.workspace_root / Path(workspace or ".").expanduser()).resolve(strict=True)
        if source != self.workspace_root:
            raise BridgeError("workspace must match the configured project")
        if not source.is_dir():
            raise BridgeError("workspace must be an existing directory")
        with self.lock, ExitStack() as leases:
            if self._active_count() >= self.max_concurrent:
                raise BridgeError("bridge concurrency limit reached")
            if task_id is not None:
                self._record(task_id)
                lease = leases.enter_context(claim_attempt(self.store.root, task_id))
                record = self._record(task_id)
                if "budget" in record or expected_attempt is not None:
                    if type(expected_attempt) is not int or expected_attempt != record["attempt"]:
                        raise BridgeError("missing or stale expected_attempt")
                if "budget" in record:
                    if partial_reviewed is not True:
                        raise BridgeError("review checkpoint evidence and set partial_reviewed")
                    if (record["status"] not in {"completed", "timed_out"}
                            or record["failure_layer"] not in {None, "wrapper"}):
                        raise BridgeError("long task stopped; inspect failure before replanning")
                    directory = self._job_dir(task_id) / "artifacts" / f"attempt-{record['attempt']}"
                    for key, name in (("patch_path", "changes.patch"), ("result_path", "result.json")):
                        path = directory / name
                        if (not path.is_file() or path.resolve() != path
                                or record[key] != str(path)):
                            raise BridgeError("checkpoint evidence missing or misplaced")
                    evidence = self.result(task_id)
                    if (evidence["reported_session"] != record["session_id"]
                            or evidence["reported_attempt"] != record["attempt"]
                            or evidence["reported_checkpoint"] != record["checkpoint_id"]):
                        raise BridgeError("checkpoint evidence mismatch")
                    if record["attempt"] >= record["budget"]["max_attempts"] or not remaining_seconds(record):
                        raise BridgeError("long task budget exhausted")
                if record["status"] not in {"completed", "failed", "timed_out"} or _pid_active(record["process_id"]):
                    raise BridgeError("previous process may still be active; inspect and stop it before resuming")
                if not record["session_id"]:
                    raise BridgeError("task has no persisted DSH session ID; start a new task instead")
                if Path(record["source_workspace"]).resolve() != source:
                    raise BridgeError("follow-up must use the same source workspace")
                if permission_mode != record["requested_permission_mode"]:
                    raise BridgeError("follow-up permission mode must match the original request")
                if session_id is not None and session_id != record["session_id"]:
                    raise BridgeError("follow-up session mismatch")
                if not record["result_path"] or self.result(task_id)["cleanup_errors"] != []:
                    raise BridgeError("clean shutdown evidence required before follow-up")
                if record["status"] != "completed" and partial_reviewed is not True:
                    raise BridgeError("inspect partial changes and set partial_reviewed before follow-up")
                record = self.store.begin_attempt(task_id, session_id=record["session_id"],
                                                  checkpoint_id=checkpoint_id)
            else:
                record = self.store.create(source, input_paths, permission_mode,
                                           total_seconds=total_seconds, max_attempts=max_attempts)
                task_id = record["task_id"]
                lease = leases.enter_context(claim_attempt(self.store.root, task_id))
                job_dir = self._job_dir(task_id)
                job_dir.mkdir(mode=0o700)
                workspace_dir = job_dir / "workspace"
                try:
                    _safe_copy_inputs(source, record["input_paths"], workspace_dir)
                    shutil.copytree(workspace_dir, job_dir / "baseline")
                except BaseException:
                    shutil.rmtree(job_dir, ignore_errors=True)
                    self.store.update(task_id, status="failed", failure_layer="mcp")
                    raise
                record = self.store.begin_attempt(task_id, checkpoint_id=checkpoint_id)
            if "budget" in record:
                timeout_seconds = min(timeout_seconds, remaining_seconds(record))
                if timeout_seconds < 1:
                    self.store.update(task_id, status="failed", failure_layer="mcp")
                    raise BridgeError("long task deadline reached")
            attempt = record["attempt"]
            progress_path = self._progress_path(task_id, attempt)
            cmd = [sys.executable, str(self.worker_script), "--permission-mode", permission_mode,
                   "--timeout-seconds", str(timeout_seconds), "--progress-file", str(progress_path)]
            if context_mode == "lean":
                cmd.extend(["--context-mode", "lean"])
            if session_id or record.get("session_id"):
                cmd.extend(["--session-id", session_id or record["session_id"]])
            elif self.worker_script == Path(__file__).with_name("deepseek_worker.py").resolve():
                cmd.append("--compact-handoff")
            active = None
            try:
                proc, guard = spawn_process(
                    cmd, cwd=self._job_dir(task_id) / "workspace",
                    env=child_environment(os.environ, permission_mode),
                    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    shell=False)
                try:
                    proc.stdin.write(task.encode("utf-8"))
                    proc.stdin.close()
                    # POSIX communicate() flushes any attached stdin, even after EOF.
                    proc.stdin = None
                except (BrokenPipeError, OSError) as exc:
                    guard.close()
                    proc.wait(timeout=5)
                    raise BridgeError("worker exited before accepting the task input") from exc
                active = ActiveJob(proc, guard, threading.Event(), threading.Event())
                active.expected_session = record.get("session_id")
                active.budgeted = "budget" in record
                active.deadline = (record["budget"]["started_at"] + record["budget"]["total_seconds"]
                                   if active.budgeted else None)
                self.active[task_id] = active
                self.store.update(task_id, process_id=proc.pid)
                active.thread = threading.Thread(target=self._monitor,
                    args=(task_id, attempt, timeout_seconds, active, lease), daemon=True)
                active.thread.start()
                leases.pop_all()
            except (OSError, RuntimeError, BridgeError, JobStoreError) as exc:
                if active is not None:
                    self.active.pop(task_id, None)
                    try:
                        active.guard.close()
                    except OSError:
                        pass
                self.store.update(task_id, status="failed", process_id=None, failure_layer="mcp")
                raise BridgeError("could not start the bounded worker process") from exc
            return self._public(self._record(task_id))

    def _monitor(self, task_id: str, attempt: int, timeout_seconds: int, active: ActiveJob, lease) -> None:
        stdout = b""
        report = {}
        wrapper_timed_out = False
        try:
            try:
                limit = timeout_seconds + 20
                if active.deadline is not None:
                    limit = min(limit, max(0, active.deadline - time.time()))
                stdout, _stderr = active.proc.communicate(timeout=limit)
            except subprocess.TimeoutExpired:
                wrapper_timed_out = True
                try:
                    active.guard.close()
                except OSError:
                    pass
                try:
                    stdout, _stderr = active.proc.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    active.proc.kill()
                    stdout, _stderr = active.proc.communicate(timeout=2)
            if stdout:
                try:
                    candidate = json.loads(stdout.decode("ascii"))
                    if isinstance(candidate, dict):
                        report = candidate
                except (UnicodeError, json.JSONDecodeError):
                    pass
            if wrapper_timed_out:
                report = {"status": "unknown", "failure_layer": "mcp", "exit_code": active.proc.returncode,
                          "cleanup_errors": ["wrapper_deadline_exceeded"]}
            try:
                active.guard.close()
            except OSError:
                report.setdefault("cleanup_errors", []).append("bridge_guard_close_failed")
            if report.get("cleanup_errors") != [] and report.get("status") == "completed":
                report.update(status="failed", failure_layer="wrapper_cleanup")
            events = read_progress_file(self._progress_path(task_id, attempt))
            record = self.store.ingest_progress(task_id, events)
            session_id = report.get("session_id") or record.get("session_id")
            if active.budgeted:
                observed = report.get("session_id")
                missing_session = not observed and report.get("status") != "timeout"
                if not wrapper_timed_out and (missing_session or (observed and active.expected_session and observed != active.expected_session)
                        or report.get("final_session_id") not in (None, observed)
                        or report.get("protocol_errors")
                        or (report.get("job_failed") and report.get("status") != "failed")
                        or (report.get("status") == "completed" and
                            (active.proc.returncode != 0 or report.get("final_reason") != "completed"))):
                    report.update(status="failed", failure_layer="protocol", answer=None)
                report.update(attempt=attempt, checkpoint_id=record["checkpoint_id"],
                              timeout_seconds=timeout_seconds)
            result_path, patch_path, outputs_zip, changed = _write_artifacts(
                self._job_dir(task_id), attempt, report, stdout)
            report["changed_paths"] = changed
            report["outputs_zip"] = str(outputs_zip)
            (result_path.parent / "result.json").write_text(
                json.dumps(report, ensure_ascii=True, indent=2) + "\n", encoding="utf-8")
            cancelled = active.cancelled.is_set()
            raw_status = report.get("status", "failed")
            status = "timed_out" if raw_status == "timeout" else raw_status
            if cancelled:
                status = "cancelled"
            if status not in {"completed", "failed", "timed_out", "cancelled", "unknown"}:
                status = "failed"
            layer = report.get("failure_layer")
            if layer not in {"wrapper", "protocol", "dsh", "wrapper_cleanup", "mcp", "unknown", None}:
                layer = "unknown"
            changes = {"status": status, "process_id": None, "session_id": session_id,
                       "failure_layer": layer, "final_reason": report.get("final_reason"),
                       "exit_code": report.get("exit_code"), "result_path": str(result_path),
                       "patch_path": str(patch_path)}
            with self.lock:
                self.store.update(task_id, **changes)
                lease.close()
                self.active.pop(task_id, None)
                active.done.set()
        except Exception:
            try:
                record = self._record(task_id)
                if record["status"] == "running":
                    self.store.update(task_id, status="unknown", failure_layer="mcp", process_id=None)
            except Exception:
                pass
        finally:
            try:
                if not active.proc.stdin.closed:
                    active.proc.stdin.close()
            except (AttributeError, OSError):
                pass
            with self.lock:
                if self.active.get(task_id) is active:
                    self.active.pop(task_id)
                lease.close()
                active.done.set()

    def status(self, task_id: str) -> dict:
        record = self._sync_progress(task_id)
        active = task_id in self.active and not self.active[task_id].done.is_set()
        return self._public(record, process_active=(None if active else _pid_active(record.get("process_id"))))

    def list(self, limit: int = 50) -> list[dict]:
        if type(limit) is not int or not 1 <= limit <= 1000:
            raise BridgeError("invalid list limit")
        jobs = []
        for record in self.store.list(limit=1000):
            if Path(record["source_workspace"]) == self.workspace_root:
                jobs.append(self._public(self._sync_progress(record["task_id"])))
                if len(jobs) == limit:
                    break
        return jobs

    def wait(self, task_id: str, wait_seconds: int = 0) -> dict:
        if not isinstance(wait_seconds, int) or not 0 <= wait_seconds <= MAX_WAIT_SECONDS:
            raise BridgeError("wait_seconds must be between 0 and 30")
        active = self.active.get(task_id)
        if active and wait_seconds:
            active.done.wait(wait_seconds)
        return self.status(task_id)

    def result(self, task_id: str) -> dict:
        record = self._record(task_id)
        if record["status"] in {"queued", "running"}:
            raise BridgeError("task is still running; call status or wait first")
        if not record["result_path"]:
            return {"task_id": task_id, "status": record["status"], "session_id": record["session_id"],
                    "failure_layer": record["failure_layer"], "result_available": False}
        path = Path(record["result_path"])
        if path.is_symlink() or self.store.root not in path.resolve().parents:
            raise BridgeError("result artifact path is unsafe")
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise BridgeError("result artifact is unavailable or corrupt") from exc
        answer = data.get("answer")
        truncated = isinstance(answer, str) and len(answer) > MAX_RETURN_TEXT
        changed_paths = data.get("changed_paths", [])
        if not isinstance(changed_paths, list):
            changed_paths = []
        details = {}
        if "budget" in record:
            details = dict(attempt=record["attempt"], checkpoint_id=record["checkpoint_id"],
                           budget=self._public(record)["budget"], history=record["history"],
                           reported_session=data.get("session_id"), reported_attempt=data.get("attempt"),
                           reported_checkpoint=data.get("checkpoint_id"),
                           timeout_seconds=data.get("timeout_seconds"))
        return {**details, "task_id": task_id, "status": record["status"], "failure_layer": record["failure_layer"],
                "session_id": record["session_id"], "final_reason": record["final_reason"],
                "usage": data.get("usage"),
                "answer": answer[:MAX_RETURN_TEXT] if truncated else answer,
                "answer_truncated": truncated, "changed_paths": changed_paths[:MAX_RETURN_PATHS],
                "changed_paths_count": len(changed_paths),
                "changed_paths_truncated": len(changed_paths) > MAX_RETURN_PATHS,
                "result_path": record["result_path"], "patch_path": record["patch_path"],
                "outputs_zip": data.get("outputs_zip"), "cleanup_errors": data.get("cleanup_errors", ["cleanup_unverified"])}

    def cancel(self, task_id: str) -> dict:
        active = self.active.get(task_id)
        if active is None:
            record = self._record(task_id)
            alive = _pid_active(record.get("process_id"))
            if alive:
                return {"task_id": task_id, "status": "unknown", "cancelled": False,
                        "reason": "previous process may still be active but is not owned by this MCP server"}
            return {"task_id": task_id, "status": record["status"], "cancelled": False,
                    "reason": "no active process owned by this MCP server"}
        active.cancelled.set()
        try:
            active.guard.close()
        except OSError:
            pass
        active.done.wait(5)
        return self.status(task_id)

    def close(self) -> None:
        with self.lock:
            active_jobs = list(self.active.items())
        for task_id, active in active_jobs:
            active.cancelled.set()
            try:
                active.guard.close()
            except OSError:
                pass
            active.done.wait(5)
            # Only the monitor holding the lease may finalize this attempt.

    def call(self, name: str, args: dict) -> dict:
        if not isinstance(args, dict):
            raise BridgeError("tool arguments must be an object")
        if name == "deepseek_task_start":
            if {"session_id", "task_id", "partial_reviewed", "expected_attempt"} & args.keys():
                raise BridgeError("use followup for persisted sessions")
            args = dict(args)
            run = args.pop("usage_run_id", None)
            if run is not None and (not isinstance(run, str) or not re.fullmatch("[a-f0-9]{32}", run)):
                raise BridgeError("invalid usage_run_id")
            receipt = self.start(**args)
            if run:
                try:
                    from agent_usage import link_job
                    linked = link_job(self.store.root, self.workspace_root, run, receipt["task_id"])
                except (ImportError, sqlite3.Error, OSError, ValueError):
                    linked = False
                receipt["usage_linked"] = linked
            return receipt
        if name == "deepseek_task_status":
            return self.status(args["task_id"])
        if name == "deepseek_task_list":
            return {"jobs": self.list(args.get("limit", 50))}
        if name == "deepseek_task_wait":
            return self.wait(args["task_id"], args.get("wait_seconds", 0))
        if name == "deepseek_task_followup":
            args = dict(args)
            if {"total_seconds", "max_attempts", "session_id", "workspace", "input_paths"} & args.keys():
                raise BridgeError("follow-up cannot change budget, session or workspace")
            task_id = args.pop("task_id")
            record = self._record(task_id)
            return self.start(task_id=task_id, task=args.pop("task"), input_paths=record["input_paths"],
                              workspace=record["source_workspace"],
                              permission_mode=args.pop("permission_mode", record["requested_permission_mode"]),
                              timeout_seconds=args.pop("timeout_seconds", MAX_TIMEOUT_SECONDS),
                              expected_attempt=args.pop("expected_attempt", None),
                              partial_reviewed=args.pop("partial_reviewed", False),
                              checkpoint_id=args.pop("checkpoint_id", None), session_id=record["session_id"])
        if name == "deepseek_task_result":
            return self.result(args["task_id"])
        if name == "deepseek_task_cancel":
            return self.cancel(args["task_id"])
        raise BridgeError("unknown tool")


class PersistentManager(JobManager):
    """MCP transports are clients. A separate supervisor owns each accepted job."""

    independent_service = False

    def start(self, *, task: str, input_paths: list[str], workspace=None,
              permission_mode="read-only", timeout_seconds=600, checkpoint_id=None,
              task_id=None, session_id=None, partial_reviewed=False,
              total_seconds=None, max_attempts=None, expected_attempt=None, context_mode="default"):
        if not isinstance(task, str) or not task.strip() or len(task.encode("utf-8")) > MAX_TASK_BYTES:
            raise BridgeError("invalid task size")
        if permission_mode not in ("read-only", "workspace-write"):
            raise BridgeError("unsupported permission mode")
        request = dict(task=task, input_paths=input_paths, workspace=workspace, context_mode=context_mode,
                       permission_mode=permission_mode, timeout_seconds=timeout_seconds,
                       checkpoint_id=checkpoint_id, task_id=task_id, session_id=session_id,
                       total_seconds=total_seconds, max_attempts=max_attempts,
                       expected_attempt=expected_attempt, partial_reviewed=partial_reviewed)
        payload = json.dumps(request, ensure_ascii=False).encode("utf-8")
        if len(payload) > MAX_RPC_LINE_BYTES:
            raise BridgeError("request exceeds bridge limit")
        if self.independent_service:
            from deepseek_service import submit
            if workspace is not None and Path(workspace).expanduser().resolve(strict=True) != self.workspace_root:
                raise BridgeError("workspace must match the configured project")
            return submit(self.store.root, self.workspace_root, request, self.max_concurrent)
        cmd = [sys.executable, str(Path(__file__).resolve()), "--supervise", str(self.workspace_root),
               "--job-root", str(self.store.root), "--worker-script", str(self.worker_script),
               "--max-concurrent", str(self.max_concurrent)]
        flags = {}
        if os.name == "nt":
            flags["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
        else:
            flags["start_new_session"] = True
        # A Windows venv launcher also retains its initial directory until exit.
        # Pin the source above and keep both supervisor processes outside it.
        launch_dir = Path(sys.executable).parent if os.name == "nt" else self.workspace_root
        proc = subprocess.Popen(cmd, cwd=launch_dir, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                env=child_environment(os.environ, permission_mode), **flags)
        # Do not wait for process exit. The only reply is an admission receipt.
        ready = threading.Event()
        reply = []

        def exchange():
            try:
                with proc.stdout:
                    with proc.stdin:
                        proc.stdin.write(payload)
                    reply.append(json.loads(proc.stdout.readline(MAX_RPC_LINE_BYTES)))
            except (OSError, ValueError):
                pass
            finally:
                ready.set()
                proc.wait()

        threading.Thread(target=exchange, daemon=True).start()
        if not ready.wait(30) or not reply:
            raise BridgeError("admission uncertain; list jobs before retrying")
        if "error" in reply[0]:
            # A rejected supervisor owns no work. Reap it before returning.
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                pass
            raise BridgeError(reply[0]["error"])
        return reply[0]

    def _sync_progress(self, task_id):
        record = self._record(task_id)
        if record["status"] == "running":
            marker = self._job_dir(task_id) / f"heartbeat-{record['attempt']}"
            try:
                age = max(0, time.time() - marker.stat().st_mtime)
            except FileNotFoundError:
                age = None
            if age is None or age > 5:
                self._recover_one(task_id)
                record = self._record(task_id)
            record["heartbeat_age_seconds"] = None if age is None else round(age, 2)
        return record

    def wait(self, task_id: str, wait_seconds: int = 0) -> dict:
        if type(wait_seconds) is not int or not 0 <= wait_seconds <= MAX_WAIT_SECONDS:
            raise BridgeError("wait_seconds must be between 0 and 30")
        deadline = time.monotonic() + wait_seconds
        while True:
            state = self.status(task_id)
            remaining = deadline - time.monotonic()
            if state["status"] not in {"queued", "running"} or remaining <= 0:
                return state
            time.sleep(min(0.2, remaining))

    def cancel(self, task_id: str) -> dict:
        record = self._record(task_id)
        if record["status"] != "running":
            return self.status(task_id)
        # Attempt-specific requests cannot cancel a later follow-up.
        (self._job_dir(task_id) / f"cancel-{record['attempt']}").touch()
        return self.wait(task_id, 5)


def supervise(args) -> int:
    """Run exactly one bounded attempt, independent of the transport lifetime."""
    manager = JobManager(JobStore(args.job_root), args.worker_script, args.max_concurrent,
                         workspace_root=args.supervise)
    try:
        request = json.loads(sys.stdin.buffer.read(MAX_RPC_LINE_BYTES + 1))
    except ValueError:
        print(json.dumps({"error": "invalid supervisor request"}), flush=True)
        return 1

    return run_attempt(manager, request, lambda result: print(json.dumps(result), flush=True))


def run_attempt(manager, request, respond) -> int:
    """Keep supervision independent of the caller's receipt channel."""
    try:
        for index in range(manager.max_concurrent):
            try:
                slot = claim_attempt(manager.store.root, f"slot-{index}")
                break
            except BridgeError:
                continue
        else:
            raise BridgeError("bridge concurrency limit reached")
        with slot:
            receipt = manager.start(**request)
            task_id = receipt["task_id"]
            folder = manager._job_dir(task_id)
            heartbeat = folder / f"heartbeat-{receipt['attempt']}"
            cancel = folder / f"cancel-{receipt['attempt']}"
            try:
                respond(receipt)
            except OSError:
                # The client may have vanished immediately after admission.
                pass
            last_size = 0
            progress = manager._progress_path(task_id, receipt["attempt"])
            while True:
                with manager.lock:
                    active = manager.active.get(task_id)
                if not active:
                    break
                try:
                    heartbeat.touch()
                    if cancel.exists():
                        manager.cancel(task_id)
                    elif progress.exists() and progress.stat().st_size != last_size:
                        last_size = progress.stat().st_size
                        manager.status(task_id)
                except (OSError, JobStoreError):
                    # The monitor still owns timeout, cleanup and finalization.
                    pass
                active.done.wait(1)
            return 0
    except (ValueError, OSError, TypeError) as exc:
        message = str(exc) if isinstance(exc, (BridgeError, JobStoreError)) else "supervisor could not admit job"
        respond({"error": message})
        return 1
    finally:
        manager.close()


def _tool_result(request_id, value, is_error=False):
    text = json.dumps(value, ensure_ascii=True, separators=(",", ":"))
    return {"jsonrpc": "2.0", "id": request_id,
            "result": {"content": [{"type": "text", "text": text}],
                       "isError": is_error}}


def _rpc_error(request_id, code, message):
    return {"jsonrpc": "2.0", "id": request_id,
            "error": {"code": code, "message": message}}


def handle_rpc(manager: JobManager, message: dict) -> dict | None:
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
        return _rpc_error(message.get("id") if isinstance(message, dict) else None, -32600, "invalid request")
    method = message.get("method")
    request_id = message.get("id")
    params = message.get("params", {})
    if not isinstance(params, dict):
        return _rpc_error(request_id, -32602, "params must be an object")
    if method == "notifications/initialized" or (isinstance(method, str) and method.startswith("notifications/")):
        return None
    if method == "initialize":
        requested_version = params.get("protocolVersion")
        supported_versions = {"2024-11-05", "2025-03-26", "2025-06-18"}
        if not isinstance(requested_version, str) or not requested_version:
            return _rpc_error(request_id, -32602, "missing MCP protocol version")
        # MCP version negotiation: answer with the newest version we support
        # when the client asks for a newer one; the client then decides.
        negotiated_version = requested_version if requested_version in supported_versions else max(supported_versions)
        return {"jsonrpc": "2.0", "id": request_id,
                "result": {"protocolVersion": negotiated_version, "capabilities": {"tools": {"listChanged": False}},
                           "serverInfo": {"name": "adaptive-agent-orchestrator-deepseek", "version": "1"}}}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": request_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": request_id, "result": {"tools": TOOL_DEFINITIONS}}
    if method == "tools/call":
        try:
            value = manager.call(params.get("name"), params.get("arguments", {}))
            return _tool_result(request_id, value)
        except (BridgeError, JobStoreError, KeyError, TypeError, ValueError) as exc:
            return _tool_result(request_id, {"error": str(exc)}, is_error=True)
        except Exception:
            return _tool_result(request_id, {"error": "internal bridge error; inspect local bridge diagnostics"}, is_error=True)
    if not isinstance(request_id, (str, int)):
        return None
    return _rpc_error(request_id, -32601, "method not found")


def run_stdio(manager: JobManager) -> int:
    try:
        max_line = MAX_RPC_LINE_BYTES
        while True:
            raw = sys.stdin.buffer.readline(max_line + 1)
            if not raw:
                break
            if len(raw) > max_line:
                while raw and not raw.endswith(b"\n"):
                    raw = sys.stdin.buffer.readline(max_line + 1)
                continue
            try:
                message = json.loads(raw.decode("utf-8"))
            except (UnicodeError, json.JSONDecodeError):
                response = _rpc_error(None, -32700, "parse error")
            else:
                response = handle_rpc(manager, message)
            if response is not None:
                sys.stdout.write(json.dumps(response, ensure_ascii=True, separators=(",", ":")) + "\n")
                sys.stdout.flush()
    finally:
        manager.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job-root", type=Path, default=default_job_root())
    parser.add_argument("--worker-script", type=Path, default=Path(__file__).with_name("deepseek_worker.py"))
    parser.add_argument("--max-concurrent", type=int, default=MAX_CONCURRENT)
    parser.add_argument("--independent-service", action="store_true",
                        help="Use the installed per-user Windows worker service for admissions")
    parser.add_argument("--supervise", nargs="?", type=Path, const=Path("."), help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        if args.supervise:
            return supervise(args)
        manager = PersistentManager(JobStore(args.job_root), args.worker_script, args.max_concurrent)
        if args.independent_service:
            if os.name != "nt" or args.worker_script.resolve() != Path(__file__).with_name("deepseek_worker.py").resolve():
                raise BridgeError("independent service requires Windows and the installed worker")
            manager.independent_service = True
        return run_stdio(manager)
    except (OSError, JobStoreError, BridgeError) as exc:
        print(f"deepseek MCP bridge startup failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
