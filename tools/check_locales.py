"""Check packaged translations or print a template for a new language."""

import ast
import json
import sys
from pathlib import Path
from string import Formatter

ROOT = Path(__file__).resolve().parents[1] / "tcv_direct"


def messages():
    keys = set()
    for source in ROOT.glob("*.py"):
        tree = ast.parse(source.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or getattr(node.func, "id", None) != "tr":
                continue
            if (
                node.args
                and isinstance(node.args[0], ast.Constant)
                and isinstance(node.args[0].value, str)
            ):
                keys.add(node.args[0].value)
    return sorted(keys)


def fields(text):
    return sorted(
        (key, spec, conversion or "")
        for _, key, spec, conversion in Formatter().parse(text)
        if key is not None
    )


def main():
    keys = messages()
    if sys.argv[1:] == ["--template"]:
        print(
            json.dumps(
                {"_language": "Language name", **{key: key for key in keys}},
                indent=2,
                ensure_ascii=False,
            )
        )
        return
    errors = []
    for path in sorted((ROOT / "locales").glob("*.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        for key in ["_language", *keys]:
            if not isinstance(data.get(key), str) or not data[key].strip():
                errors.append(f"{path.name}: missing {key!r}")
            elif fields(key) != fields(data[key]):
                errors.append(f"{path.name}: changed placeholders in {key!r}")
        print(f"{path.name}: {len(keys)} source strings checked")
    if errors:
        raise SystemExit("\n".join(errors))


if __name__ == "__main__":
    main()
