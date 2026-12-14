"""Run rules against added lines, touched paths, shell commands and commit messages."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Collection
from dataclasses import dataclass, field

from agent_guard.diff import FileDiff
from agent_guard.rules import Rule, path_matches

# An agent (or person) can keep a flagged line by explaining why on that line:
#   foo = bar  # agent-guard: allow no-ts-any reason why this one is fine
ALLOW_RE = re.compile(r"agent-guard:\s*allow\s+([a-z0-9-]+)(?:\s+(\S.*))?")
MAX_SNIPPET = 160
HIDDEN_REASON = "[reason hidden]"


def sensitive(rule: Rule) -> str | None:
    """Why this rule's matched lines must not be repeated anywhere (log, agent messages, terminal), or None.

    The log is kept for months and agent messages go to the model provider, so a flagged secret or personal
    detail would otherwise be copied far beyond the file it was found in. Rules opt in with check.redact.
    """
    if rule.id == "no-secrets" or rule.check.get("redact") == "secret":
        return "it may hold a secret"
    if rule.check.get("private_terms") or rule.check.get("redact"):
        return "it may hold personal details"
    return None


def sensitive_patterns(rules: list[Rule]) -> list[re.Pattern[str]]:
    """Use the same privacy patterns on text that isn't a file diff, without raising extra warnings."""
    return [p for r in rules if r.kind == "added-line-forbidden" and sensitive(r) for p in r.patterns()]


@dataclass
class Finding:
    rule: Rule
    detail: str
    path: str | None = None
    line: int | None = None
    text: str | None = field(default=None, repr=False)
    suppressed: str | None = field(default=None, repr=False)  # reason given with agent-guard: allow
    source_lines: Collection[int | str] = field(default=(), repr=False)
    redaction: str | None = field(init=False)

    def __post_init__(self) -> None:
        self.redaction = sensitive(self.rule)
        if not self.source_lines:
            # Outside a repository, edits carry text but no line numbers.
            self.source_lines = (self.line if self.line is not None else self.text or "",)

    @property
    def key(self) -> str:
        """Stable across line shifts, so a warning is not repeated after unrelated edits."""
        basis = f"{self.rule.id}|{self.path}|{(self.text or self.detail).strip()}"
        return hashlib.sha1(basis.encode("utf-8", "replace")).hexdigest()[:16]

    @property
    def where(self) -> str:
        if self.path and self.line:
            return f"{self.path}:{self.line}"
        return self.path or ""

    def snippet(self) -> str:
        if self.redaction:
            where = f" in {self.where}" if self.where else ""
            return f"[line hidden{where} because {self.redaction}]"
        t = (self.text or "").strip()
        return t if len(t) <= MAX_SNIPPET else t[: MAX_SNIPPET - 1] + "…"

    def to_event(self) -> dict:
        return {
            "rule": self.rule.id,
            "severity": self.rule.severity,
            "path": self.path,
            "line": self.line,
            "snippet": self.snippet() or self.detail[:MAX_SNIPPET],
            "suppressed": HIDDEN_REASON if self.suppressed and self.redaction else self.suppressed,
        }


def redact_shared_lines(findings: list[Finding]) -> list[Finding]:
    """Protect a line across rules before suppressed findings are filtered out."""
    hidden = {(f.path, row): why for f in findings if (why := sensitive(f.rule)) for row in f.source_lines}
    if not hidden:
        return findings
    for f in findings:
        if f.redaction:
            continue
        for row in f.source_lines:
            if why := hidden.get((f.path, row)):
                f.redaction = why
                break
    return findings


def _redact_input(rules: list[Rule], findings: list[Finding], text: str) -> list[Finding]:
    """A command or commit message can appear in several warnings, including a suppressed one."""
    if not findings:
        return findings
    why = next((f.redaction for f in findings if f.redaction), None)
    if not why and any(p.search(text) for p in sensitive_patterns(rules)):
        why = "it may hold a secret or personal details"
    if why:
        for f in findings:
            f.redaction = f.redaction or why
    return findings


def _allowed(rule: Rule, text: str) -> str | None:
    for m in ALLOW_RE.finditer(text):
        if m.group(1) == rule.id:
            return (m.group(2) or "no reason given").strip()
    return None


def _excluded(rule: Rule, path: str, exclude_paths: list[str]) -> bool:
    return not rule.applies(path) or path_matches(path, exclude_paths)


def _multiline(rule: Rule, f: FileDiff, patterns: list[re.Pattern[str]], hits: list[Finding]) -> None:
    """Keep the single fallback warning, but protect every line covered by a private match."""
    private = sensitive(rule)
    if hits and not private:
        return
    block = "\n".join(t for _, t in f.added)
    rows = set(hits[0].source_lines) if hits else set()
    for pattern in patterns:
        offset = start = 0
        for m in pattern.finditer(block):
            if not hits:
                hits.append(Finding(rule, rule.title, f.path, None, m.group(0)))
            start += block.count("\n", offset, m.start())  # count from the previous match, not the start of the file
            offset = m.start()
            end = start + block.count("\n", offset, m.end()) + 1
            rows.update(n if n is not None else t for n, t in f.added[start:end])
            hits[0].source_lines = rows
            if not private:
                return


def check_files(rules: list[Rule], files: list[FileDiff], exclude_paths: list[str] | None = None,
                include_size: bool = True) -> list[Finding]:
    exclude_paths = exclude_paths or []
    findings: list[Finding] = []
    for rule in rules:
        kind = rule.kind
        if kind == "added-line-forbidden":
            pats = rule.patterns()
            allow = [re.compile(p) for p in rule.check.get("allow_patterns") or []]
            for f in files:
                if f.binary or f.status == "D" or _excluded(rule, f.path, exclude_paths):
                    continue
                hits = []
                for lineno, text in f.added:
                    if any(p.search(text) for p in pats) and not any(a.search(text) for a in allow):
                        hits.append(Finding(rule, rule.title, f.path, lineno, text, _allowed(rule, text)))
                if rule.check.get("multiline"):
                    _multiline(rule, f, pats, hits)
                findings.extend(hits)
        elif kind == "added-line-required":
            pats = rule.patterns()
            for f in files:
                if f.binary or f.status == "D" or not f.added or _excluded(rule, f.path, exclude_paths):
                    continue
                if not any(p.search(t) for _, t in f.added for p in pats):
                    findings.append(Finding(rule, f"{rule.title} (no added line matches)", f.path))
        elif kind == "path-forbidden":
            forbidden = rule.check.get("paths") or []
            allowed = rule.check.get("allow") or []
            for f in files:
                for p in {f.path, f.old_path} - {None, ""}:
                    # exclude_paths only skips file *contents*; path rules are about the paths themselves.
                    if path_matches(p, forbidden) and not path_matches(p, allowed) and not path_matches(p, rule.exclude):
                        findings.append(Finding(rule, f"{rule.title}: {p}", p))
                        break
        elif kind == "diff-size" and include_size:
            counted = [f for f in files if not path_matches(f.path, exclude_paths)
                       and not path_matches(f.path, rule.exclude)]
            n_files = len(counted)
            n_lines = sum(len(f.added) for f in counted)
            max_files = rule.check.get("max_files")
            max_lines = rule.check.get("max_added_lines")
            if (max_files and n_files > max_files) or (max_lines and n_lines > max_lines):
                findings.append(Finding(rule, f"{rule.title}: {n_files} files, {n_lines} added lines"))
    return redact_shared_lines(findings)


def check_command(rules: list[Rule], command: str) -> list[Finding]:
    findings: list[Finding] = []
    if not command:
        return findings
    for rule in rules:
        if rule.kind != "command-forbidden":
            continue
        allow = [re.compile(p) for p in rule.check.get("allow_patterns") or []]
        for p in rule.patterns():
            m = p.search(command)
            if m and not any(a.search(command) for a in allow):
                findings.append(Finding(rule, rule.title, text=command, suppressed=_allowed(rule, command)))
                break
    return _redact_input(rules, findings, command)


def commit_subject(message: str, comment_char: str = "#") -> str:
    for line in message.splitlines():
        s = line.strip()
        if s and not s.startswith(comment_char):
            return s
    return ""


def check_commit_message(rules: list[Rule], message: str) -> list[Finding]:
    findings: list[Finding] = []
    subject = commit_subject(message)
    if not subject:
        return findings
    for rule in rules:
        if rule.kind != "commit-message":
            continue
        allow = [re.compile(p) for p in rule.check.get("allow") or []]
        if any(a.search(subject) for a in allow):
            continue
        if not any(p.search(subject) for p in rule.patterns()):
            findings.append(Finding(rule, rule.title, text=subject))
    return _redact_input(rules, findings, message)


def active(findings: list[Finding]) -> list[Finding]:
    return [f for f in findings if not f.suppressed]
