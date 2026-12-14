"""Is every agent still wired up? Also spots agents that have no adapter yet."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from agent_guard import adapters as ad
from agent_guard import config, events, messages, secrets, skills
from agent_guard.paths import contract, expand, git_hooks_dir, guard_bin, private_terms_file, repo_root
from agent_guard.rules import global_rules, private_terms, validate

# Agents we know about but may not have an adapter for yet: binaries and config dirs.
KNOWN_AGENTS: dict[str, dict[str, list[str]]] = {
    "aider": {"bin": ["aider"], "dirs": []},
    "goose": {"bin": ["goose"], "dirs": ["~/.config/goose"]},
    "amp": {"bin": ["amp"], "dirs": ["~/.config/amp"]},
    "qwen-code": {"bin": ["qwen"], "dirs": ["~/.qwen"]},
    "kiro": {"bin": ["kiro", "kiro-cli"], "dirs": ["~/.kiro"]},
    "crush": {"bin": ["crush"], "dirs": ["~/.config/crush"]},
    "factory-droid": {"bin": ["droid"], "dirs": ["~/.factory"]},
    "cursor-agent": {"bin": ["cursor-agent"], "dirs": []},
    "copilot-cli": {"bin": ["copilot"], "dirs": []},
    "kimi": {"bin": ["kimi"], "dirs": ["~/.kimi"]},
    "cline": {"bin": ["cline"], "dirs": ["~/.cline"]},
    "windsurf": {"bin": ["windsurf"], "dirs": ["~/.codeium/windsurf"]},
    "trae": {"bin": ["trae"], "dirs": ["~/.trae"]},
    "qoder": {"bin": ["qoder", "qodercli"], "dirs": ["~/.qoder"]},
    "augment": {"bin": ["auggie"], "dirs": ["~/.augment"]},
    "continue": {"bin": ["cn"], "dirs": ["~/.continue"]},
    "iflow": {"bin": ["iflow"], "dirs": ["~/.iflow"]},
    "junie": {"bin": ["junie"], "dirs": ["~/.junie"]},
    "pi": {"bin": [], "dirs": ["~/.pi"]},
}


def _global_hooks_path() -> str:
    r = subprocess.run(["git", "config", "--global", "--get", "core.hooksPath"], capture_output=True, text=True)
    return r.stdout.strip()


OPENCODE_LOG = "~/.local/share/opencode/log/opencode.log"


def opencode_plugin_error(plugin_file: Path) -> str | None:
    """The cause, if OpenCode's own log says the last attempt to load our plugin failed."""
    log = expand(OPENCODE_LOG)
    if not log.is_file():
        return None
    try:
        with log.open("rb") as fh:
            fh.seek(max(0, log.stat().st_size - 2_000_000))
            tail = fh.read().decode("utf-8", errors="replace").splitlines()
    except OSError:
        return None
    mine = [line for line in tail if str(plugin_file) in line and ("loading plugin" in line or "failed to load" in line)]
    if not mine or "failed to load" not in mine[-1]:
        return None
    cause = mine[-1].split("cause=", 1)[-1]
    return cause[:240]


def local_hook_overrides(repos: list[Path] | None = None) -> list[tuple[Path, str]]:
    """Repos under scan_roots whose own core.hooksPath (e.g. husky) replaces the global agent-guard hooks."""
    out: list[tuple[Path, str]] = []
    for repo in config.find_repos() if repos is None else repos:
        r = subprocess.run(["git", "-C", str(repo), "config", "--local", "--get", "core.hooksPath"],
                           capture_output=True, text=True)
        hp = r.stdout.strip()
        if hp and Path(os.path.expanduser(hp)) != git_hooks_dir():
            out.append((repo, hp))
    return out


def results() -> list[tuple[str, str]]:
    """(level, message) with level in ok | warn | fail | info."""
    out: list[tuple[str, str]] = []
    add = out.append

    gb = guard_bin()
    add(("ok", f"guard runtime at {contract(gb)}") if os.access(gb, os.X_OK)
        else ("fail", f"guard runtime missing at {contract(gb)} (run ./install.sh)"))
    lb = expand("~/.local/bin/guard")
    add(("ok", "`guard` is on PATH via ~/.local/bin") if lb.is_symlink() and Path(os.readlink(lb)) == gb
        else ("warn", "~/.local/bin/guard is not linked to the runtime"))

    hp = _global_hooks_path()
    if hp and Path(os.path.expanduser(hp)) == git_hooks_dir():
        ok = all(os.access(git_hooks_dir() / h, os.X_OK) for h in ("pre-commit", "commit-msg"))
        add(("ok", "global git hooks active") if ok else ("fail", "git hook dispatcher missing in ~/.agent-guard/git-hooks"))
    else:
        add(("fail", f"git core.hooksPath is {hp or 'unset'}, expected {contract(git_hooks_dir())}"))
    repos, timed_out = config.scan_repos()
    for root in timed_out:
        add(("warn", f"finding repos under {root} took over {config.FIND_TIMEOUT}s, so repo checks only cover the "
                     f"{len(repos)} found in time. Narrow scan_roots in config.yaml"))
    for repo, own in local_hook_overrides(repos):
        add(("warn", f"{contract(repo)} sets its own core.hooksPath ({own}), so agent-guard's commit checks don't run "
                     f"there. Add `{contract(gb)} git pre-commit` and `{contract(gb)} git commit-msg \"$1\"` to those "
                     "hooks, or remove the local setting"))

    rules = global_rules("active")
    bad = [f"{r.id}: {'; '.join(validate(r))}" for r in rules if validate(r)]
    add(("fail", "invalid rules: " + " | ".join(bad)) if bad else ("ok", f"{len(rules)} active rules valid"))
    out.extend(_private_terms_status(rules))
    cands = global_rules("candidate")
    if cands:
        add(("warn", f"{len(cands)} rule proposal(s) waiting for you: {', '.join(r.id for r in cands)} (run `guard review`)"))
    add(("ok", "gitleaks available for secret scanning") if secrets.available()
        else ("warn", "gitleaks not installed; secret checks use built-in patterns only (brew install gitleaks)"))

    target = repo_root() / "global" / "AGENTS.md"
    instructions = messages.global_instructions().strip()
    if instructions:
        add(("ok", f"global/AGENTS.md loaded ({len(instructions.splitlines())} lines)"))
    else:
        add(("fail", "global/AGENTS.md is missing, empty or unreadable. Restore it as a nonempty UTF-8 file "
                     "so linked agents receive the shared instructions"))
    covered_bins: set[str] = set()
    covered_dirs: set[str] = set()
    for a in ad.load_all():
        covered_bins.update(a.detect_binaries)
        covered_dirs.update(str(expand(p)) for p in a.detect_paths)
        if not a.detected():
            add(("info", f"{a.title}: not installed, skipped"))
            continue
        for p in map(expand, a.instructions):
            if p.is_symlink() and Path(os.readlink(p)) == target:
                continue
            add(("fail", f"{a.title}: {contract(p)} does not point to the global AGENTS.md"))
        present = ad.hooks_present(a)
        if present is False:
            add(("fail", f"{a.title}: agent-guard hooks missing in {a.hooks_file}"))
        elif present:
            add(("ok", f"{a.title}: instructions + hooks wired"))
        else:
            add(("ok", f"{a.title}: instructions wired (no hook support)"))
        if a.notes:
            add(("info", f"{a.title}: {a.notes}"))
    out.extend(skills.status(ad.load_all()))

    seen = {r.get("agent") for r in events.read_log(_days_ago(30))}
    for a in ad.load_all():
        if not a.detected() or ad.hooks_present(a) is not True:
            continue
        if a.hooks_writer == "opencode-plugin":
            err = opencode_plugin_error(expand(a.hooks_file))
            if err:
                add(("fail", f"{a.title}: OpenCode failed to load the agent-guard plugin: {err}"))
                continue
        if a.name not in seen:
            add(("warn", f"{a.title}: no hook events from it in 30 days. Start a session to check its hooks run"
                         + (f" ({a.notes})" if a.notes else "")))

    for name, spec in KNOWN_AGENTS.items():
        bins = [b for b in spec["bin"] if b not in covered_bins and shutil.which(b)]
        dirs = [d for d in spec["dirs"] if str(expand(d)) not in covered_dirs and expand(d).exists()]
        if bins or dirs:
            found = ", ".join(bins + [contract(expand(d)) for d in dirs])
            add(("warn", f"unwired agent: {name} ({found}) — add adapters/{name}.yaml, then `guard install`"))
    return out


# ------------------------------------------------------------------ probe

PROBE_EVENT = {"claude-settings": "SessionStart", "codex-hooks": "SessionStart", "gemini-settings": "SessionStart",
               "cursor-hooks": "sessionStart", "copilot-hooks": "sessionStart"}


def _our_command(obj: object) -> str | None:
    """The agent-guard hook command inside one event's hook groups, in any agent's layout."""
    if isinstance(obj, dict):
        for k in ("command", "bash"):
            v = obj.get(k)
            if isinstance(v, str) and ad.MARK in v:
                return v
        obj = list(obj.values())
    if isinstance(obj, list):
        for v in obj:
            found = _our_command(v)
            if found:
                return found
    return None


def probe() -> list[tuple[str, str]]:
    """Run each wired agent's session-start hook command the way the agent would, into a throwaway log.

    Catches a hook that is configured but broken (moved runtime, bad Python, output the agent would reject). It
    can't see whether the agent itself calls the hook; a session started in that agent shows that.
    """
    out: list[tuple[str, str]] = []
    with tempfile.TemporaryDirectory(prefix="agent-guard-probe-") as tmp:
        for a in ad.load_all():
            if not a.detected() or ad.hooks_present(a) is not True:
                continue
            event = PROBE_EVENT.get(a.hooks_writer)
            if event is None:
                out.append(("info", f"{a.title}: agent-guard runs inside it as a plugin, which only starting "
                                    f"{a.title} can check"))
                continue
            try:
                configured = _our_command((ad._read_json(expand(a.hooks_file)).get("hooks") or {}).get(event))
            except (OSError, json.JSONDecodeError) as e:
                out.append(("fail", f"{a.title}: can't read {a.hooks_file}: {e}"))
                continue
            expected = _our_command(ad.hook_spec(a).get(event))
            if not configured:
                out.append(("fail", f"{a.title}: no agent-guard {event} hook in {a.hooks_file}; run `guard install`"))
            elif configured != expected:
                out.append(("warn", f"{a.title}: its {event} hook command isn't the one `guard install` writes, so "
                                    "--probe won't run it; check it, then run `guard install`"))
            else:
                out.append(_run_probe(a, configured, event, Path(tmp) / a.name))
    out.append(("info", "--probe ran each agent's own hook command. Whether the agent itself calls it shows once you "
                        "start a session there: look for it in `guard report` or the dashboard's Health view"))
    return out


def _run_probe(a: ad.Adapter, command: str, event: str, state: Path) -> tuple[str, str]:
    session = f"agent-guard-probe-{a.name}"
    root = str(repo_root())
    payload = {"hook_event_name": event, "session_id": session, "sessionId": session, "conversation_id": session,
               "cwd": root, "workspace_roots": [root], "source": "startup"}
    env = {**os.environ, "AGENT_GUARD_HOME": str(state), "AGENT_GUARD_NOTIFY": "0"}
    started = time.perf_counter()
    try:
        r = subprocess.run(command, shell=True, input=json.dumps(payload), capture_output=True, text=True, env=env,
                           cwd=root, timeout=30)
    except subprocess.TimeoutExpired:
        return ("fail", f"{a.title}: its {event} hook didn't answer within 30 s")
    ms = round((time.perf_counter() - started) * 1000)
    if r.returncode != 0:
        last = ((r.stderr or r.stdout).strip().splitlines() or ["no output"])[-1]
        return ("fail", f"{a.title}: its {event} hook exited {r.returncode}: {last[:200]}")
    if r.stdout.strip():
        try:
            json.loads(r.stdout)
        except json.JSONDecodeError:
            return ("fail", f"{a.title}: its {event} hook printed something that isn't JSON, which {a.title} rejects")
    try:
        lines = (state / "log" / "events.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = []
    if not any('"session_start"' in ln and f'"agent": "{a.name}"' in ln for ln in lines):
        return ("fail", f"{a.title}: its {event} hook ran, but agent-guard didn't record the session")
    return ("ok", f"{a.title}: its {event} hook runs agent-guard and answers in {ms} ms")


def _private_terms_status(rules: list) -> list[tuple[str, str]]:
    users = [r.id for r in rules if r.check.get("private_terms")]
    if not users:
        return []
    f = private_terms_file()
    if not private_terms():
        return [("warn", f"{', '.join(users)} match your private terms, but {contract(f)} is missing or empty. Put "
                         "your real name, usernames and private e-mail addresses in it, one per line (it is never "
                         "committed), then `chmod 600` it")]
    if f.stat().st_mode & 0o077:
        return [("warn", f"{contract(f)} is readable by other users on this Mac; run `chmod 600` on it")]
    return [("ok", f"private terms loaded for {', '.join(users)} ({len(private_terms())} terms)")]


def _days_ago(n: int) -> float:
    import time

    return time.time() - n * 86400


def quick_issues() -> list[str]:
    """Problems worth a notification (pending proposals and quiet agents only show in `guard doctor`)."""
    return [m for lvl, m in results() if lvl in ("fail", "warn") and "proposal" not in m and "no hook events" not in m]


def render(res: list[tuple[str, str]]) -> str:
    icon = {"ok": "✓", "warn": "!", "fail": "✗", "info": "·"}
    return "\n".join(f"{icon[lvl]} {msg}" for lvl, msg in res)
