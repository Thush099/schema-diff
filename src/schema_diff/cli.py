"""CLI for schema-diff."""

from __future__ import annotations

import argparse
import json
import logging
import sys

from .diff import diff_schemas


def format_text(result) -> str:
    lines = [f"schema-diff: {result.summary()}"]
    if not result.changes:
        lines.append("  No changes detected.")
        return "\n".join(lines)
    for c in result.changes:
        icon = {"breaking": "BREAKING", "non-breaking": "OK", "warning": "WARN"}[c.severity]
        lines.append(f"  [{icon}] {c.path}: {c.message}")
    return "\n".join(lines)


def _load_schema(path: str):
    with open(path, encoding="utf-8-sig") as f:
        schema = json.load(f)
    if not isinstance(schema, (dict, bool)):
        raise ValueError(f"{path}: top-level JSON value must be an object or boolean")
    return schema


logger = logging.getLogger("schema_diff")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="schema-diff",
        description="Compare two JSON Schema files and report breaking vs non-breaking changes.",
    )
    parser.add_argument("old", help="Path to the old/base JSON Schema file")
    parser.add_argument("new", help="Path to the new JSON Schema file")
    parser.add_argument("--json", action="store_true", dest="json_out", help="Output as JSON")
    parser.add_argument(
        "--fail-on-breaking", action="store_true", help="Exit 1 if breaking changes found"
    )
    args = parser.parse_args(argv)

    try:
        old_schema = _load_schema(args.old)
        new_schema = _load_schema(args.new)
    except (OSError, ValueError) as e:
        print(f"schema-diff: error reading schema: {e}", file=sys.stderr)
        return 2

    result = diff_schemas(old_schema, new_schema)

    if args.json_out:
        payload = {
            "summary": result.summary(),
            "has_breaking": result.has_breaking,
            "changes": [
                {
                    "path": c.path,
                    "kind": c.kind,
                    "severity": c.severity,
                    "old": c.old,
                    "new": c.new,
                    "message": c.message,
                }
                for c in result.changes
            ],
        }
        print(json.dumps(payload, indent=2))
    else:
        print(format_text(result))

    if args.fail_on_breaking and result.has_breaking:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
