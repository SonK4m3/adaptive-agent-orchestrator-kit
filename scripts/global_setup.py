"""Install the Codex kit and its portable global defaults, or detach the defaults."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib

import manage

TEMPLATE = manage.ROOT / "guides" / "GLOBAL-AGENTS.md"
SERVER = "deepseek_async"


def read(path):
    return path.read_bytes() if path.exists() else None


def replace(path, before, after):
    if read(path) != before:
        raise RuntimeError(f"Concurrent change at {path}")
    if after is None:
        path.unlink()
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        stream.write(after)
    try:
        if before is not None:
            shutil.copymode(path, tmp)
        if read(path) != before:
            raise RuntimeError(f"Concurrent change at {path}")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def plan(home, detach=False):
    instructions = home / "AGENTS.md"
    override = home / "AGENTS.override.md"
    config = home / "config.toml"
    for path in (instructions, override, config):
        manage.ensure_safe_path(home, path)
    if not detach and (read(override) or b"").strip():
        raise RuntimeError("AGENTS.override.md takes precedence. Review it before global setup.")
    defaults = TEMPLATE.read_text(encoding="utf-8").strip()
    entry = dict(command=Path(sys.executable).absolute().as_posix(),
                 args=[(home / "scripts/deepseek_mcp.py").as_posix()],
                 enabled=True, startup_timeout_sec=15, tool_timeout_sec=60)
    table = "[mcp_servers.deepseek_async]\n" + "\n".join(
        f"{key} = {json.dumps(value)}" for key, value in entry.items())
    changes = []
    for path, body, marker in (
        (instructions, defaults, "<!-- ao-global-{} -->"),
        (config, table, "# ao-global-{}"),
    ):
        raw = read(path)
        old = raw or b""
        text = old.decode("utf-8-sig")
        nl = "\r\n" if b"\r\n" in old else "\n"
        start, end = marker.format("begin"), marker.format("end")
        block = (start + "\n" + body + "\n" + end + "\n").replace("\n", nl).encode()
        found = start in text or end in text
        if found and (text.count(start) != 1 or text.count(end) != 1 or block not in old):
            raise RuntimeError(f"Changed or conflicting managed block in {path}. Preserve and review it.")
        if detach:
            if not found:
                continue
            new = old.replace(block, b"", 1)
        else:
            if found:
                continue
            if path == instructions:
                if defaults in text.replace("\r\n", "\n"):
                    continue
                if "# Automatic Codex and DeepSeek collaboration" in text:
                    raise RuntimeError("Existing custom routing. Review AGENTS.md first.")
            new = old + (nl.encode() if old and not old.endswith(b"\n") else b"") + block
        if path == config:
            expected = tomllib.loads(text)
            servers = expected.setdefault("mcp_servers", {})
            if detach:
                if servers.get(SERVER) != entry:
                    raise RuntimeError("MCP registration changed")
                del servers[SERVER]
            elif SERVER in servers:
                if servers[SERVER] == entry:
                    continue
                raise RuntimeError("Existing deepseek_async differs. No overwrite.")
            else:
                servers[SERVER] = entry
            actual = tomllib.loads(new.decode("utf-8-sig"))
            actual.setdefault("mcp_servers", {})
            if expected != actual:
                raise RuntimeError("Unexpected TOML changes")
        changes.append((path, raw, new or None))
    return changes


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--target")
    parser.add_argument("--detach", action="store_true", help="Remove only the global blocks before uninstall")
    parser.add_argument("--preview", action="store_true")
    args = parser.parse_args()
    home = manage.codex_home(args.target)
    manage.validate_release()
    changes = plan(home, args.detach)
    print("Codex home:", home, "detach" if args.detach else "install skills, roles, MCP and usage")
    for path, _, _ in changes:
        print("Global block:", path)
    if args.preview:
        return
    if not args.detach:
        subprocess.run([sys.executable, str(manage.ROOT / "scripts/manage.py"), "install",
                        "--target", str(home)], check=True)
    done = []
    try:
        for path, old, new in changes:
            replace(path, old, new)
            done.append((path, old, new))
    except BaseException:
        for path, old, new in reversed(done):
            replace(path, new, old)
        raise
    if not args.detach:
        if not shutil.which("dsh"):
            print("DSH missing. Install and authenticate DeepSeek Harness before delegation.")
        print("Restart Codex. Verify DSH authentication separately. No credentials installed.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Global setup failed: {exc}")
