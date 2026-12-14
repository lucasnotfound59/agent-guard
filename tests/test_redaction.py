"""Flagged secrets and personal details are never copied into the log, agent messages or the dashboard."""

import json
import os
import stat

import pytest

from agent_guard import cli, events, hooks, messages, secrets
from agent_guard.checks import Finding, active, check_command, check_commit_message, check_files
from agent_guard.dashboard import data
from agent_guard.diff import FileDiff, from_text
from agent_guard.paths import log_file, private_terms_file
from agent_guard.rules import Rule, global_rules
from tests.test_private_terms import private_rule

FAKE_KEY = "AKIA" "ABCDEFGHIJKLMNOP"  # the documented AWS example format, not a real key


def secret_finding():
    rule = next(r for r in global_rules("active") if r.id == "no-secrets")
    findings = check_files([rule], [from_text("app.py", f"AWS = '{FAKE_KEY}'\n")])
    assert findings, "no-secrets should flag the fake key"
    return findings[0]


def test_secret_lines_are_hidden_everywhere():
    f = secret_finding()
    assert FAKE_KEY not in f.snippet() and "line hidden" in f.snippet() and "app.py" in f.snippet()
    assert FAKE_KEY not in json.dumps(f.to_event())
    assert FAKE_KEY not in messages.for_agent([f]) and FAKE_KEY not in messages.for_terminal([f], "staged changes")
    assert f.key  # dedupe still works on the real line


def test_private_term_and_opt_in_rules_are_hidden_but_others_are_not():
    private = Rule(id="p", title="P", severity="hard", status="active", why="w", fix="f",
                   check={"kind": "added-line-forbidden", "pattern": "jane@corp", "private_terms": True})
    opt_in = Rule(id="o", title="O", severity="soft", status="active", why="w", fix="f",
                  check={"kind": "added-line-forbidden", "pattern": "token", "redact": "secret"})
    plain = Rule(id="n", title="N", severity="soft", status="active", why="w", fix="f",
                 check={"kind": "added-line-forbidden", "pattern": "TODO"})
    lines = from_text("a.md", "mail jane@corp\nmy token\n# TODO later\n")
    by_rule = {f.rule.id: f.snippet() for f in check_files([private, opt_in, plain], [lines])}
    assert "personal details" in by_rule["p"] and "jane@corp" not in by_rule["p"]
    assert "secret" in by_rule["o"]
    assert by_rule["n"] == "# TODO later"


def test_overlapping_warnings_are_safe_across_outputs(repo, capsys):
    (repo / "src").mkdir()
    path = "src/main.ts"
    (repo / path).write_text(f'let x: any = "{FAKE_KEY}"\nlet y: any = 2\n')
    assert cli.main(["check", "--path", str(repo), "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert {(f["rule"], f["line"]) for f in result} == {("no-secrets", 1), ("no-ts-any", 1), ("no-ts-any", 2)}
    assert all("line hidden" in f["snippet"] for f in result if f["line"] == 1)
    assert any(f["snippet"] == "let y: any = 2" for f in result)
    payload = {"event": "post_edit", "cwd": str(repo), "files": [path]}
    hook = hooks.run("test", "generic", "auto", json.dumps(payload))
    checked = data.check({"mode": "working", "repo": str(repo)})
    for output in (json.dumps(result), hook, json.dumps(checked), log_file().read_text()):
        assert "no-ts-any" in output and "no-secrets" in output and FAKE_KEY not in output


def test_kept_sensitive_lines_hide_reasons_even_without_line_numbers():
    rules = global_rules()
    loose = from_text("src/a.ts", f"let x: any // agent-guard: allow no-secrets test {FAKE_KEY}\nlet y: any\n")
    found = check_files(list(reversed(rules)), [loose])
    assert len(found) == 3 and len(active(found)) == 2
    assert [f.to_event()["suppressed"] for f in found if f.suppressed] == ["[reason hidden]"]
    assert FAKE_KEY not in json.dumps([f.to_event() for f in found])
    assert "let y: any" in messages.for_agent(active(found))
    assert FAKE_KEY not in messages.for_terminal(active(found), "test")


def test_gitleaks_only_match_hides_other_warnings_at_that_location():
    rules = {r.id: r for r in global_rules()}
    base = check_files([rules["no-ts-any"]], [FileDiff("a.ts", added=[(5, "let x: any = 'sensitive'")])])
    extra = Finding(rules["no-secrets"], "gitleaks", "a.ts", 5, "REDACTED")
    merged = secrets.merge(base, [extra])
    assert len(merged) == 2 and all("line hidden" in f.snippet() for f in merged)


def test_gitleaks_range_extends_a_duplicate_without_hiding_nearby_lines():
    rules = {r.id: r for r in global_rules()}
    secret = rules["no-secrets"]
    base = check_files([secret, rules["no-ts-any"]], [
        FileDiff("a.ts", added=[(3, FAKE_KEY), (4, "let x: any"), (5, "let y: any")]),
        FileDiff("b.ts", added=[(4, "let z: any")]),
    ])
    extra = secrets._to_findings([{"File": "a.ts", "StartLine": 3, "EndLine": 4}], secret)
    merged = secrets.merge(base, extra)
    assert len(merged) == 4
    assert {(f.path, f.line) for f in merged if "line hidden" in f.snippet()} == {("a.ts", 3), ("a.ts", 4)}


@pytest.mark.parametrize("numbered", [True, False])
def test_multiline_redaction_covers_each_matching_line(numbered):
    private = Rule("private-block", "Private", "hard", "active",
                   {"kind": "added-line-forbidden", "pattern": "begin\n.*?\nend", "multiline": True, "redact": True})
    plain = Rule("ordinary", "Ordinary", "soft", "active", {"kind": "added-line-forbidden", "pattern": "value"})
    lines = ["begin", "value one", "end", "value safe", "begin", "value two", "end"]
    diff = FileDiff("a.txt", added=[(n if numbered else None, t) for n, t in enumerate(lines, 10)])
    found = check_files([plain, private], [diff])
    assert [f.snippet() for f in found if "line hidden" not in f.snippet()] == ["value safe"]


@pytest.mark.parametrize("check,prefix", [(check_command, "git push --force "), (check_commit_message, "update ")])
def test_sensitive_inputs_redact_existing_warnings_only(check, prefix):
    private_terms_file().parent.mkdir(parents=True, exist_ok=True)
    private_terms_file().write_text("PrivateAlias\n")
    rules = [*global_rules(), private_rule()]
    for value in (FAKE_KEY, "PrivateAlias"):
        [warning] = check(rules, prefix + value)
        assert "line hidden" in warning.snippet() and value not in json.dumps(warning.to_event())
    assert check(rules, "fix: " + FAKE_KEY) == []
    assert check(rules, prefix + "safe")[0].snippet() == prefix + "safe"


def test_dashboard_search_uses_only_visible_text_for_older_logs():
    events.log("suppressed", rule="no-secrets", snippet="old value", suppressed=FAKE_KEY)
    events.log("finding", rule="no-ts-any", snippet=f'let x: any = "{FAKE_KEY}"')
    events.log("rule_error", rule="numbers", error=f"ValueError: invalid integer {FAKE_KEY}")
    cache = data.LogCache()
    assert data.activity(cache, "all", {"q": FAKE_KEY})["total"] == 0
    assert FAKE_KEY not in json.dumps(data.overview(cache, "all"))
    assert FAKE_KEY not in json.dumps(data.activity(cache, "all", {}))


def test_dashboard_hides_legacy_gitleaks_matches_in_other_warnings():
    # The external scanner can recognize values the built-in patterns cannot.
    fields = {"ts": events.now_iso(), "agent": "test", "kind": "commit", "repo": "work", "path": "x.ts"}
    events.log("finding", **fields, line=7, rule="no-ts-any", snippet="value known only to external scanner")
    events.log("finding", **fields, line=7, rule="no-secrets", snippet="[line hidden]")
    events.log("finding", **fields, line=8, rule="no-ts-any", snippet="safe neighboring value")
    page = data.activity(data.LogCache(), "all", {"rule": "no-ts-any"})
    assert [i["snippet"] for i in page["items"]] == ["safe neighboring value", "[line hidden]"]


def test_dashboard_refreshes_privacy_filter_when_terms_change(monkeypatch):
    monkeypatch.setattr(data, "global_rules", lambda status: [private_rule()] if status == "active" else [])
    events.log("finding", rule="no-ts-any", snippet="let PrivateAlias: any")
    cache = data.LogCache()
    assert data.activity(cache, "all", {"q": "PrivateAlias"})["total"] == 1
    private_terms_file().write_text("PrivateAlias\n")
    assert data.activity(cache, "all", {"q": "PrivateAlias"})["total"] == 0
    assert "PrivateAlias" in log_file().read_text()  # historical files stay untouched


def test_log_is_private_and_older_logs_are_tightened():
    events.log("finding", rule="x")
    assert stat.S_IMODE(log_file().stat().st_mode) == 0o600
    assert stat.S_IMODE(log_file().parent.stat().st_mode) == 0o700
    os.chmod(log_file(), 0o644)
    os.chmod(log_file().parent, 0o755)
    events.log("finding", rule="y")
    assert stat.S_IMODE(log_file().stat().st_mode) == 0o600
    assert stat.S_IMODE(log_file().parent.stat().st_mode) == 0o700


def test_logged_findings_no_longer_carry_the_secret():
    f = secret_finding()
    events.log("finding", agent="claude", kind="edit", **f.to_event())
    assert FAKE_KEY not in log_file().read_text()


def test_dashboard_hides_snippets_logged_by_older_versions():
    events.log("finding", agent="claude", rule="no-secrets", severity="hard", snippet=f"AWS = '{FAKE_KEY}'")
    events.log("finding", agent="claude", rule="no-ts-any", severity="soft", snippet="const x: any = 1")
    d = data.activity(data.LogCache(), "all", {}, 0, 10)
    snippets = {i["rule"]: i["snippet"] for i in d["items"]}
    assert FAKE_KEY not in snippets["no-secrets"] and "line hidden" in snippets["no-secrets"]
    assert snippets["no-ts-any"] == "const x: any = 1"
