"""Summarize a numeric JSONL column locally. Each row represents one sample."""
import argparse
import json
import math
from pathlib import Path
from statistics import median


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("metric")
    parser.add_argument("--group", help="String label column, up to 50 groups")
    args = parser.parse_args()
    groups = {}
    with args.path.open(encoding="utf-8-sig") as stream:
        for index, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                label = row[args.group] if args.group else "all"
                value = row[args.metric]
                if not isinstance(label, str) or not label or len(label) > 80:
                    raise ValueError
                if type(value) not in (int, float) or not math.isfinite(value):
                    raise ValueError
            except (ValueError, TypeError, KeyError, OverflowError):
                parser.error(f"Invalid sample or group on line {index}")
            groups.setdefault(label, []).append(value)
            if len(groups) > 50:
                parser.error("Too many groups. Select a less granular column.")
    if not groups:
        parser.error("No samples")
    for label, values in sorted(groups.items()):
        values.sort()
        print(json.dumps(dict(group=label, metric=args.metric, n=len(values),
                              median=median(values), p95=values[math.ceil(.95*len(values))-1]),
                         allow_nan=False))


if __name__ == "__main__":
    main()
