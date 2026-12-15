"""Keep the public rule list and the interactive examples aligned with the engine."""

import json
import re
import subprocess
import sys

import yaml

from agent_guard import __version__
from agent_guard.checks import check_command, check_commit_message, check_files
from agent_guard.diff import from_text
from agent_guard.paths import repo_root
from agent_guard.rules import global_rules


def test_site_matches_distribution():
    root = repo_root()
    package = json.loads((root / "npm/manifest.json").read_text())
    page = (root / "site/index.html").read_text()
    assert package["name"] in page and "v" + __version__ in page
    source = (root / "site/app.js").read_text()
    entries = re.findall(r"\['([a-z-]+)','(hard|soft)','(code|commands|commits)'", source)
    categories = {"command-forbidden": "commands", "commit-message": "commits", "diff-size": "commits"}
    expected = [(r.id, r.severity, categories.get(r.kind, "code")) for r in global_rules()]
    assert sorted(entries) == sorted(expected)


def test_browser_asset_urls_are_current():
    subprocess.run([sys.executable, "scripts/site_assets.py", "--check"], cwd=repo_root(), check=True)


def test_browser_pattern_export_is_current():
    subprocess.run([sys.executable, "scripts/site_rules.py", "--check"], cwd=repo_root(), check=True)


def test_demo_examples_trigger_and_clear_the_displayed_warning():
    demos = json.loads((repo_root() / "site/examples.json").read_text())
    rules = global_rules()
    assert sorted(d["id"] for d in demos) == sorted(r.id for r in rules)
    cases = []
    for demo in demos:
        before = demo["before"] * demo.get("repeat", 1)
        for text, path, expected in [(before, demo["path"], {demo["id"]}),
                                     (demo["after"], demo.get("afterPath", demo["path"]), set())]:
            case = {"mode": demo["mode"], "path": path, "text": text}
            assert set(cli_hits(rules, case)) == expected
            cases.append(case)
    for r in rules:
        mode = "command" if r.kind == "command-forbidden" else "edit"
        # Compare the examples in the original release rules too, including Git options and path exclusions.
        examples = yaml.safe_load(r.file.read_text()).get("examples", {})
        for text in examples.get("bad", []) + examples.get("good", []):
            cases.append({"mode": mode, "path": examples.get("path", ""), "text": text})
    cases.extend([
        {"mode": "edit", "path": "src/app.ts", "text": "let x: any = 1\nconsole.log(x)"},
        {"mode": "edit", "path": "src/app.d.ts", "text": "let x: any"},
        {"mode": "edit", "path": "tests/api.test.ts", "text": "console.log(5)"},
        {"mode": "edit", "path": "src/loader.ts", "text": "try { run() } catch (err) {\n  }"},
        {"mode": "edit", "path": "lib.ts", "text": "let x: any // agent-guard: allow no-ts-any library type"},
        {"mode": "commit", "text": "# comment\n\nfix: handle empty values"},
        {"mode": "command", "text": "git config --global --get core.hooksPath"},
    ])
    script = """
      import { readFileSync } from 'node:fs';
      import { compile, check } from './site/checker.mjs';
      const patterns = compile(JSON.parse(readFileSync('site/patterns.json')));
      const cases = JSON.parse(readFileSync(0, 'utf8'));
      process.stdout.write(JSON.stringify(cases.map(c => check(patterns, c).map(hit => hit.id).sort())));
    """
    out = subprocess.run(["node", "--input-type=module", "-e", script], cwd=repo_root(),
                         input=json.dumps(cases), capture_output=True, text=True, check=True, timeout=20)
    for case, hits in zip(cases, json.loads(out.stdout), strict=True):
        assert hits == sorted(cli_hits(rules, case)), case


def cli_hits(rules, case):
    text = case["text"]
    if case["mode"] == "edit":
        findings = check_files(rules, [from_text(case["path"], text)])
    elif case["mode"] == "command":
        findings = check_command(rules, text)
    else:
        findings = check_commit_message(rules, text)
    return [f.rule.id for f in findings if not f.suppressed]
