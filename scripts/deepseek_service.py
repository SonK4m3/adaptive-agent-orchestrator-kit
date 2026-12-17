"""Windows user service. Task Scheduler owns one process per accepted attempt."""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid

from deepseek_jobs import JobStore, default_job_root
from deepseek_mcp import BridgeError, JobManager, MAX_RPC_LINE_BYTES, run_attempt


def protect(data, decrypt=False):
    """DPAPI CurrentUser, with UI disabled for unattended operation."""
    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("ptr", ctypes.c_void_p)]

    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.addressof(buffer))
    dest = Blob()
    lib = ctypes.WinDLL("crypt32", use_last_error=True)
    fn = lib.CryptUnprotectData if decrypt else lib.CryptProtectData
    if not fn(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(dest)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(dest.ptr, dest.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dest.ptr))


# Fixed PowerShell program. Inputs are data, never interpolated shell commands.
SCHEDULER = r"""
$ErrorActionPreference = 'Stop'
$service = New-Object -ComObject Schedule.Service
$service.Connect()
$folder = $service.GetFolder('\')
$user = [Security.Principal.WindowsIdentity]::GetCurrent()
$name = 'Adaptive-DeepSeek-' + $user.User.Value + '-' + $env:AO_ROOT_ID
$arguments = '-E -s "' + $env:AO_SCRIPT + '" run --job-root "' + $env:AO_ROOT + '" --ticket "$(Arg0)"'
$current = $null
try { $current = $folder.GetTask($name) } catch {
    if ($_.Exception.HResult -ne -2147024894) { throw }
}
if ($current) {
    $definition = $current.Definition
    $action = $definition.Actions.Item(1)
    if ($definition.Actions.Count -ne 1 -or $action.Path -ne $env:AO_PYTHON -or
        $action.Arguments -cne $arguments -or $definition.Triggers.Count -ne 0 -or
        $definition.Principal.RunLevel -ne 0 -or $definition.Principal.LogonType -ne 3) {
        throw 'Existing registration differs. Inspect Task Scheduler.'
    }
} elseif ($env:AO_OP -ne 'install') { throw 'Service is not registered' }
switch ($env:AO_OP) {
    'install' {
        if (!$current) {
            $def = $service.NewTask(0)
            $def.Principal.UserId = $user.User.Value
            $def.Principal.LogonType = 3
            $def.Principal.RunLevel = 0
            $def.Settings.MultipleInstances = 0
            $def.Settings.DisallowStartIfOnBatteries = $false
            $def.Settings.StopIfGoingOnBatteries = $false
            $def.Settings.ExecutionTimeLimit = 'PT15M'
            $action = $def.Actions.Create(0)
            $action.Path = $env:AO_PYTHON
            $action.Arguments = $arguments
            $action.WorkingDirectory = Split-Path -Parent $env:AO_SCRIPT
            $null = $folder.RegisterTaskDefinition($name, $def, 2, $user.User.Value, $null, 3)
        }
        Write-Output $name
    }
    'status' { Write-Output "$name enabled=$($current.Enabled) active=$($current.GetInstances(0).Count)" }
    'dispatch' { $null = $current.Run($env:AO_TICKET) }
    'uninstall' {
        if ($current.GetInstances(0).Count) { throw 'Drain running attempts first' }
        $folder.DeleteTask($name, 0)
    }
}
"""


def scheduler(root, operation, ticket=""):
    root = root.resolve()
    env = dict(os.environ, AO_OP=operation, AO_TICKET=ticket, AO_ROOT=str(root),
               AO_ROOT_ID=hashlib.sha256(os.fsencode(str(root).casefold())).hexdigest()[:16],
               AO_SCRIPT=str(Path(__file__).resolve()),
               AO_PYTHON=str(Path(sys.executable).with_name("pythonw.exe")))
    if operation == "install" and not Path(env["AO_PYTHON"]).is_file():
        raise BridgeError("pythonw.exe required beside the MCP interpreter")
    ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    result = subprocess.run([str(ps), "-NoProfile", "-NonInteractive", "-Command", SCHEDULER],
                            env=env, cwd=Path(__file__).parent, timeout=15, capture_output=True,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    if result.returncode:
        if operation != "dispatch":
            print(result.stderr.decode(errors="replace")[:600], file=sys.stderr)
        raise BridgeError("check independent worker service registration and account")
    return result.stdout.decode(errors="replace").strip()


def publish(path, data):
    tmp = path.with_suffix(".handoff-tmp")
    try:
        tmp.write_bytes(protect(json.dumps(data, ensure_ascii=False).encode()))
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def prune_handoffs(root):
    """Remove only abandoned encrypted handoffs, never job records or artifacts."""
    cutoff = time.time() - 900
    for item in root.iterdir():
        if re.fullmatch(r"[0-9a-f]{32}\.(pending|claimed|receipt|handoff-tmp)", item.name):
            try:
                if item.is_file() and not item.is_symlink() and item.stat().st_mtime < cutoff:
                    item.unlink()
            except OSError:
                continue


def submit(root, workspace, request, limit):
    prune_handoffs(root)
    ticket = uuid.uuid4().hex
    pending = root / (ticket + ".pending")
    reply = root / (ticket + ".receipt")
    deadline = time.monotonic() + 35
    publish(pending, dict(ticket=ticket, workspace=str(workspace), request=request,
                          expires=time.time() + 25, limit=limit))
    try:
        try:
            scheduler(root, "dispatch", ticket)
        except subprocess.TimeoutExpired as exc:
            raise BridgeError("service admission uncertain; list jobs before retrying") from exc
        while time.monotonic() < deadline:
            if reply.exists():
                result = json.loads(protect(reply.read_bytes(), decrypt=True))
                if "error" in result:
                    raise BridgeError(result["error"])
                return result
            time.sleep(0.1)
        raise BridgeError("service admission uncertain; list jobs before retrying")
    finally:
        pending.unlink(missing_ok=True)
        reply.unlink(missing_ok=True)


def consume(root, ticket):
    if not re.fullmatch("[0-9a-f]{32}", ticket):
        raise BridgeError("invalid dispatch ticket")
    source = root / (ticket + ".pending")
    claimed = root / (ticket + ".claimed")
    source.rename(claimed)
    try:
        if claimed.stat().st_size > MAX_RPC_LINE_BYTES + 65536:
            raise BridgeError("oversized dispatch")
        data = json.loads(protect(claimed.read_bytes(), decrypt=True))
        if data["ticket"] != ticket or not 0 < data["expires"] - time.time() <= 25:
            raise BridgeError("invalid or expired dispatch")
        return data
    finally:
        claimed.unlink(missing_ok=True)


def run(root, ticket):
    data = consume(root, ticket)
    if not Path(data["workspace"]).is_absolute():
        raise BridgeError("service requires an absolute workspace")
    worker = Path(__file__).with_name("deepseek_worker.py")
    manager = JobManager(JobStore(root), worker, data["limit"], workspace_root=Path(data["workspace"]))
    reply = root / (ticket + ".receipt")

    def respond(result):
        publish(reply, dict(result, execution_host="windows-task-scheduler"))

    try:
        return run_attempt(manager, data["request"], respond)
    finally:
        # The client normally removes the receipt immediately. A lost client
        # may leave it behind until the next submission prunes stale files.
        prune_handoffs(root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["install", "status", "uninstall", "run"])
    parser.add_argument("--job-root", type=Path, default=default_job_root())
    parser.add_argument("--ticket", default="")
    args = parser.parse_args()
    if os.name != "nt":
        parser.error("requires Windows Task Scheduler")
    root = args.job_root.resolve()
    if args.operation == "run":
        return run(root, args.ticket)
    if args.operation == "install":
        JobStore(root)
    print(scheduler(root, args.operation))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
