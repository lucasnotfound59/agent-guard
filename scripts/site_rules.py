"""Export only the shipped pattern data needed by the browser playground."""

import json
import re
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agent_guard.rules import _glob_re


def glob(pattern):
    """Match the full path or the last component, just as rules.path_matches does."""
    source = _glob_re(pattern.removeprefix("/")).pattern
    return source if "/" in pattern else "(?:^|/)" + source[1:]


def pattern(source, ignore=False):
    """Port Python's flags, named groups and the one quoted shell conditional to JS."""
    if source.startswith("(?x)"):
        # Preserve whitespace and hash characters in character classes and escapes.
        source = re.sub(r"\\.|\[(?:\\.|[^\\\]])*\]|(#[^\n]*|\s+)",
                        lambda m: "" if m[1] else m[0], source[4:])
    if source.startswith("(?i)"):
        ignore, source = True, source[4:]
    variable = r"\$(?:PWD|OLDPWD|\{(?:PWD|OLDPWD)\})"
    source = source.replace('(?P<dir_quote>")?' + variable + r'(?(dir_quote)(?:/+\.{1,2})*/*")',
                            '(?:"' + variable + r'(?:/+\.{1,2})*/*"|' + variable + ')')
    source = source.replace(r"(?i:core\.hookspath)", r"[cC][oO][rR][eE]\.[hH][oO][oO][kK][sS][pP][aA][tT][hH]")
    source = re.sub(r"\(\?P=(\w+)\)", r"\\k<\1>", source.replace("(?P<", "(?<"))
    if "(?(" in source:
        raise ValueError("Unsupported regex conditional")
    return [source, "i" if ignore else ""]


def export():
    rules = []
    for path in sorted((ROOT / "rules" / "active").glob("*.yaml")):
        # Read approved public patterns directly. Runtime matching can include machine-local private terms.
        rule = yaml.safe_load(path.read_text(encoding="utf-8"))
        check = rule["check"]
        kind = check["kind"]
        entry = {"id": rule["id"], "kind": kind, "severity": rule["severity"]}
        if kind in ("added-line-forbidden", "command-forbidden", "commit-message"):
            raw = check.get("patterns") or [check["pattern"]]
            entry["patterns"] = [pattern(s, check.get("ignore_case")) for s in raw]
            allow = check.get("allow" if kind == "commit-message" else "allow_patterns", [])
            if allow:
                entry["allow"] = [pattern(p) for p in allow]
            if check.get("multiline"):
                entry["multiline"] = True
        elif kind == "path-forbidden":
            entry["paths"] = [glob(p) for p in check["paths"]]
            entry["exceptions"] = [glob(p) for p in check.get("allow", [])]
        elif kind == "diff-size":
            entry["maxLines"] = check["max_added_lines"]
        else:
            raise ValueError(f"Unhandled playground rule kind {kind}")
        if rule.get("applies_to") and rule["applies_to"] != ["**"]:
            entry["apply"] = [glob(p) for p in rule["applies_to"]]
        if rule.get("exclude"):
            entry["exclude"] = [glob(p) for p in rule["exclude"]]
        if rule["id"] == "no-check-suppression":
            entry["note"] = "agent-guard: allow no-check-suppression This detector matches suppression directives."
        rules.append(entry)
    return rules


if __name__ == "__main__":
    output = ROOT / "site/patterns.json"
    content = "[\n" + ",\n".join("  " + json.dumps(r) for r in export()) + "\n]\n"
    if "--check" in sys.argv:
        if output.read_text() != content:
            raise SystemExit("Regenerate the public patterns with python scripts/site_rules.py")
    else:
        output.write_text(content, encoding="utf-8")
