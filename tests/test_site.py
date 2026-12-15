"""Keep the public rule list and the interactive examples aligned with the engine."""

import json
import re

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


def test_demo_examples_trigger_and_clear_the_displayed_warning():
    source = (repo_root() / "site/app.js").read_text()
    demos = re.findall(r"(edit|command|commit): \['([^']+)', '([^']+)', '([^']+)',\s*'([^']+)'", source)
    assert len(demos) == 3
    rules = global_rules()
    for mode, name, before, after, warning in demos:
        def warnings(text):
            if mode == "edit":
                return check_files(rules, [from_text(name, text)])
            return (check_command if mode == "command" else check_commit_message)(rules, text)
        assert [f.rule.id for f in warnings(before)] == [warning]
        assert not warnings(after)
