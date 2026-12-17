#!/usr/bin/env python3
"""Render the kit's Codex role TOMLs as Claude Code subagent Markdown files."""
from __future__ import annotations

import json
import os
from pathlib import Path
import tomllib

EFFORTS = ("low", "medium", "high")
TEXT_SWAPS = (("CODEX_HOME", "CLAUDE_CONFIG_DIR"), (".codex", ".claude"), ("Codex", "Claude"))


def load_mapping(path: Path) -> dict:
    data = tomllib.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != 1 or data.get("name") != "claude":
        raise RuntimeError(f"Invalid Claude runtime mapping: {path}")
    for key in ("models", "tools"):
        if not isinstance(data.get(key), dict):
            raise RuntimeError(f"Claude mapping is missing [{key}]")
    return data


def claude_home(arg: str | None) -> Path:
    raw = arg or os.environ.get("CLAUDE_CONFIG_DIR") or str(Path.home() / ".claude")
    return Path(raw).expanduser().absolute()


def adapt_text(text: str) -> str:
    for old, new in TEXT_SWAPS:
        text = text.replace(old, new)
    return text


def _tools(role: dict, name: str, mapping: dict) -> list[str] | None:
    override = mapping.get("roles", {}).get(name, {})
    if override.get("inherit_tools"):
        return None
    base = mapping["tools"].get(role["sandbox_mode"])
    if base is None:
        raise RuntimeError(f"No Claude tools mapped for sandbox_mode {role['sandbox_mode']!r} ({name})")
    return [*base, *(t for t in override.get("extra_tools", []) if t not in base)]


def render_agent(source: Path, mapping: dict) -> str:
    role = tomllib.loads(source.read_text(encoding="utf-8"))
    name = role.get("name")
    if name != source.stem:
        raise RuntimeError(f"Role name must match file name: {source.name}")
    for key in ("description", "model", "model_reasoning_effort", "sandbox_mode", "developer_instructions"):
        if not isinstance(role.get(key), str) or not role[key].strip():
            raise RuntimeError(f"{source.name}: missing {key}")
    model = mapping["models"].get(role["model"])
    if model is None:
        raise RuntimeError(f"{source.name}: no Claude model mapped for {role['model']!r}")
    effort = role["model_reasoning_effort"]
    if effort not in EFFORTS:
        raise RuntimeError(f"{source.name}: unsupported effort {effort!r}")
    tools = _tools(role, name, mapping)
    note = mapping.get("roles", {}).get(name, {}).get("note", "")
    head = ["---", f"name: {name}", f"description: {json.dumps(role['description'])}"]
    if tools is not None:
        head.append("tools: " + ", ".join(tools))
    head += [f"model: {model}", f"effort: {effort}", "---"]
    body = adapt_text(role["developer_instructions"].strip())
    if note:
        body += "\n\nClaude Code runtime note: " + note
    return "\n".join(head) + "\n\n" + body + "\n"


def render_roles(role_paths: list[Path], mapping: dict, out_dir: Path) -> list[Path]:
    """Write one ao_*.md per role into out_dir and return the generated paths."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for source in role_paths:
        dest = out_dir / f"{source.stem}.md"
        dest.write_text(render_agent(source, mapping), encoding="utf-8", newline="\n")
        written.append(dest)
    return written
