"""Read a focused source excerpt or digest a saved log. Local, read-only, no cache files."""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
from log_digest import digest


def select_symbol(lines, symbol):
    tree = ast.parse("\n".join(lines))
    definitions = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
    scope = tree
    ranges = []
    headers = set()
    for part in symbol.split("."):
        # Refuse overloads, conditional or ambiguous definitions rather than guessing.
        matches = [n for n in scope.body if isinstance(n, definitions) and n.name == part]
        if len(matches) != 1:
            raise ValueError("missing or ambiguous symbol, use --lines or inspect full source")
        scope = matches[0]
        start = min([scope.lineno] + [d.lineno for d in scope.decorator_list])
        headers.update(range(start, scope.body[0].lineno))
    ranges.append((start, scope.end_lineno))
    refs = {n.id for n in ast.walk(scope) if isinstance(n, ast.Name)}
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            if any((alias.asname or alias.name.split(".")[0]) in refs or alias.name == "*"
                   for alias in node.names):
                ranges.append((node.lineno, node.end_lineno))
        elif isinstance(node, definitions) and node.name in refs:
            # Supply definition locations, never infer the full call graph.
            headers.add(node.lineno)
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if any(isinstance(t, ast.Name) and t.id in refs for t in targets):
                ranges.append((node.lineno, node.end_lineno))
    for lo, hi in ranges:
        headers.update(range(lo, hi + 1))
    return sorted(headers)


def source(args):
    path = args.path.resolve(strict=True)
    if not path.is_file() or path.stat().st_size > 4 * 1024 * 1024:
        raise ValueError("expected regular source <=4 MiB, use targeted local search")
    raw = path.read_bytes()
    if b"\0" in raw:
        raise ValueError("binary or unsupported encoding")
    key = hashlib.sha256(json.dumps([str(path), args.symbol, args.lines, args.limit, args.chars,
                                     "context-v1"]).encode() + raw).hexdigest()[:24]
    if args.seen == key:
        print("unchanged", key)
        return
    lines = raw.decode("utf-8-sig").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if lines[-1] == "":
        lines.pop()
    if args.symbol:
        selected = select_symbol(lines, args.symbol)
    else:
        lo, hi = map(int, args.lines.split(":"))
        if not 1 <= lo <= hi or lo > len(lines):
            raise ValueError("invalid range, use 1-based START:END")
        selected = range(lo, min(hi, len(lines)) + 1)
    output = []
    remaining = args.chars
    for i in selected:
        row = f"{i} {lines[i - 1]}"
        if len(output) >= args.limit or len(row) + 1 > remaining:
            break
        output.append(row)
        remaining -= len(row) + 1
    label = f"view={key}" if len(output) == len(selected) else "partial"
    print(f"{label} shown={len(output)}/{len(selected)} file_lines={len(lines)}")
    print("\n".join(output))
    if len(output) < len(selected):
        print(f"TRUNCATED at line {selected[len(output)]}, expand --lines or --chars before deciding")
        return 2


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    src = modes.add_parser("source")
    src.add_argument("path", type=Path)
    selection = src.add_mutually_exclusive_group(required=True)
    selection.add_argument("--symbol", help="Python name or Class.method")
    selection.add_argument("--lines", help="inclusive START:END for UTF-8 text")
    src.add_argument("--seen", help="view ID retained in the current task")
    src.add_argument("--limit", type=int, default=100)
    src.add_argument("--chars", type=int, default=8000)
    log = modes.add_parser("log")
    log.add_argument("path", type=Path)
    log.add_argument("--exit-code", type=int, required=True, help="original process exit code")
    log.add_argument("--limit", type=int, default=12)
    args = parser.parse_args()
    if args.limit < 1 or getattr(args, "chars", 1) < 1:
        parser.error("limits must be positive")
    try:
        if args.mode == "source":
            return source(args)
        if not args.path.is_file():
            raise ValueError("expected saved log file")
        with args.path.open("rb") as raw:
            bom = raw.read(2)
        encoding = "utf-16" if bom in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
        with args.path.open(encoding=encoding, errors="replace") as stream:
            result = digest(stream, args.limit)
        print(json.dumps(dict(result, exit_code=args.exit_code), ensure_ascii=False))
        return args.exit_code if 0 <= args.exit_code <= 255 else 1
    except (OSError, ValueError, SyntaxError, RecursionError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
