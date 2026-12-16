"""Shared loopback Streamable HTTP MCP service with an optional task dashboard."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from deepseek_jobs import JobStore, default_job_root
from deepseek_mcp import PersistentManager, MAX_TIMEOUT_SECONDS, MAX_WAIT_SECONDS

UI_URI = "ui://adaptive-agent-orchestrator/deepseek-dashboard.html"
DEFAULT_PORT = 8765
MIN_PORT = 1
MAX_PORT = 65535


def validate_port(port: int) -> int:
    if not isinstance(port, int) or isinstance(port, bool) or not MIN_PORT <= port <= MAX_PORT:
        raise ValueError(f"port must be an integer in range {MIN_PORT}..{MAX_PORT}, got {port!r}")
    return port


def _parse_port(value: str) -> int:
    try:
        port = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(
            f"port must be an integer in range {MIN_PORT}..{MAX_PORT}, got {value!r}") from exc
    try:
        return validate_port(port)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from exc


def create_server(workspace_root: Path, job_root: Path | None = None, worker_script: Path | None = None,
                  port: int = DEFAULT_PORT):
    port = validate_port(port)
    try:
        from mcp.server.fastmcp import FastMCP
    except ImportError as exc:
        raise RuntimeError("HTTP MCP requires mcp>=1.28,<2. Use a dedicated venv and python -m pip install -r requirements-mcp-http.txt") from exc

    workspace_root = workspace_root.expanduser().resolve(strict=True)
    if not workspace_root.is_dir():
        raise ValueError("workspace root must be a directory")
    manager = PersistentManager(JobStore(job_root or default_job_root()),
                         worker_script or Path(__file__).with_name("deepseek_worker.py"),
                         workspace_root=workspace_root)
    app = FastMCP("adaptive-agent-orchestrator-deepseek", host="127.0.0.1", port=port,
                  streamable_http_path="/mcp", json_response=True,
                  instructions="Local shared DeepSeek job service. Tasks run from an allowlisted workspace snapshot; inspect patches before applying.")
    html = (Path(__file__).resolve().parents[1] / "mcp_apps" / "deepseek_dashboard.html").read_text(encoding="utf-8")
    @app.resource(UI_URI, name="DeepSeek task dashboard", mime_type="text/html;profile=mcp-app",
                  meta={"ui": {"prefersBorder": True}})
    def dashboard_resource() -> str:
        return html

    @app.tool(description="Start a bounded DSH job from the configured workspace snapshot.",
               meta={"ui": {"resourceUri": UI_URI}})
    def deepseek_task_start(task: str, input_paths: list[str], permission_mode: str = "read-only",
                            timeout_seconds: int = MAX_TIMEOUT_SECONDS, checkpoint_id: str | None = None,
                            total_seconds: int | None = None, max_attempts: int | None = None) -> dict:
        return manager.start(task=task, input_paths=input_paths, workspace=str(workspace_root),
                             permission_mode=permission_mode, timeout_seconds=timeout_seconds,
                             checkpoint_id=checkpoint_id, total_seconds=total_seconds, max_attempts=max_attempts)

    @app.tool(description="Read task status and sanitized progress.", meta={"ui": {"resourceUri": UI_URI}})
    def deepseek_task_status(task_id: str) -> dict:
        return manager.status(task_id)

    @app.tool(description="List recent task status summaries.", meta={"ui": {"resourceUri": UI_URI}})
    def deepseek_task_list(limit: int = 50) -> dict:
        return {"jobs": manager.list(limit)}

    @app.tool(description="Wait up to 30 seconds and return status.", meta={"ui": {"resourceUri": UI_URI}})
    def deepseek_task_wait(task_id: str, wait_seconds: int = 0) -> dict:
        return manager.wait(task_id, min(MAX_WAIT_SECONDS, max(0, wait_seconds)))

    @app.tool(description="Read a bounded task result and artifact paths.", meta={"ui": {"resourceUri": UI_URI}})
    def deepseek_task_result(task_id: str) -> dict:
        return manager.result(task_id)

    @app.tool(description="Cancel a task owned by this shared service.", meta={"ui": {"resourceUri": UI_URI}})
    def deepseek_task_cancel(task_id: str) -> dict:
        return manager.cancel(task_id)

    @app.tool(description="Continue a persisted DSH session inside its original workspace.",
               meta={"ui": {"resourceUri": UI_URI}})
    def deepseek_task_followup(task_id: str, task: str, timeout_seconds: int = MAX_TIMEOUT_SECONDS,
                               partial_reviewed: bool = False, checkpoint_id: str | None = None,
                               expected_attempt: int | None = None) -> dict:
        return manager.call("deepseek_task_followup", {"task_id": task_id, "task": task, "partial_reviewed": partial_reviewed,
                            "expected_attempt": expected_attempt, "checkpoint_id": checkpoint_id,
                            "timeout_seconds": timeout_seconds})

    def close() -> None:
        manager.close()
    return app, close


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace-root", type=Path, default=Path.cwd())
    parser.add_argument("--job-root", type=Path, default=default_job_root())
    parser.add_argument("--worker-script", type=Path, default=Path(__file__).with_name("deepseek_worker.py"))
    parser.add_argument("--port", type=_parse_port, default=DEFAULT_PORT,
                        help=f"Loopback listen port ({MIN_PORT}..{MAX_PORT}, default {DEFAULT_PORT})")
    args = parser.parse_args(argv)
    try:
        app, close = create_server(args.workspace_root, args.job_root, args.worker_script, port=args.port)
        try:
            app.run(transport="streamable-http")
        finally:
            close()
        return 0
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"deepseek HTTP MCP startup failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
