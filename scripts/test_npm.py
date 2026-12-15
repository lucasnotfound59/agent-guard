"""Exercise the packed CLI offline, including an isolated install and uninstall."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

archive = Path(sys.argv[1]).resolve()
with tarfile.open(archive) as packed:
    assert all(p.isfile() and p.name.startswith("package/") and ".." not in Path(p.name).parts for p in packed)
    assert not any(x in p.name for p in packed for x in (".npmrc", ".git/", "__pycache__", "rules/candidates",
                                                         "rules/retired", "node_modules/", "/tests/", "/site/"))
    info = json.load(packed.extractfile("package/package.json"))
    assert not info.get("scripts")
    assert not info.get("dependencies")
    assert packed.getmember("package/bin/agent-guard.cjs").mode & 0o111

with tempfile.TemporaryDirectory(prefix="guard npm ") as tmp:
    root = Path(tmp)
    home, work, prefix = root / "home", root / "repo", root / "node"
    home.mkdir()
    work.mkdir()
    local_env = subprocess.check_output(["git", "rev-parse", "--local-env-vars"], text=True).splitlines()
    env = {k: v for k, v in os.environ.items() if k not in local_env and not k.startswith("AGENT_GUARD_")}
    env.update(HOME=str(home), AGENT_GUARD_USER_HOME=str(home), AGENT_GUARD_NOTIFY="0",
               GIT_CONFIG_GLOBAL=str(home / ".gitconfig"), GIT_CONFIG_NOSYSTEM="1",
               npm_config_cache=str(root / "cache"), npm_config_userconfig=str(root / "empty.npmrc"))

    def run(*args, expect=0, stdin=None, **overrides):
        result = subprocess.run(args, cwd=work, env={**env, **overrides}, input=stdin, capture_output=True,
                                text=True, timeout=40)
        assert result.returncode == expect, (args, result.returncode, result.stdout, result.stderr)
        return result.stdout

    run("npm", "install", "-g", "--prefix", prefix, "--offline", "--no-fund", "--no-audit", archive)
    cli = prefix / "bin/agent-guard"
    assert run(cli, "--version").strip() == "agent-guard " + info["version"]
    assert "--staged" in run(cli, "check", "--help")
    shipped = {p.stem for p in (Path(__file__).resolve().parents[1] / "rules/active").glob("*.yaml")}
    assert shipped and {r["id"] for r in json.loads(run(cli, "rules", "--json"))} == shipped
    assert "conventional-commits" in run(cli, "check", "--message", "updated stuff")
    assert run(cli, "check", "--message", "fix: correct spelling", "--json").strip() == "[]"
    assert run(cli, "hook", "--agent", "gemini", "--format", "gemini",
               AGENT_GUARD_PYTHON="missing-python-binary") == "{}"
    assert not (home / ".agent-guard").exists()
    run("git", "init", "-q")
    (work / "src").mkdir()
    (work / "src/input.ts").write_text("let value: any = 1\n")
    (work / "yaml.py").write_text("raise AssertionError('should not load from cwd')\n")
    found = json.loads(run(cli, "check", "--json", "--strict", expect=1))
    assert any(f["rule"] == "no-ts-any" and f["path"] == "src/input.ts" for f in found)
    assert "dry run" in run(cli, "install", "--dry-run")
    assert not (home / ".agent-guard/bin/guard").exists()
    assert not (home / ".gitconfig").exists()
    run(cli, "install")
    state = home / ".agent-guard"
    launcher = state / "bin/guard"
    assert run("git", "config", "--global", "--get", "core.hooksPath").strip() == str(state / "git-hooks")
    assert (state / "npm/policy/global/AGENTS.md").is_file()
    assert "no-ts-any" in run(launcher, "check")
    results = json.loads(run(launcher, "doctor", "--json"))
    assert any(row["level"] == "ok" and "global/AGENTS.md" in row["message"] for row in results)
    run(cli, "install")
    # The persisted hook must still work after npm cache eviction.
    prefix.rename(root / "relocated")
    assert "no-ts-any" in run(launcher, "check")
    run(launcher, "uninstall")
    assert not launcher.exists()
    run("git", "config", "--global", "--get", "core.hooksPath", expect=1)
    print("Verified package, offline install, isolated checks, hooks, cache independence and undo.")
