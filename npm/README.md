# agent-guard

A shared rulebook for AI coding agents. Catch mistakes in new lines, commands and Git commits, with the file, reason and suggested fix. Warnings leave the decision to you.

[Website](https://agentguard.lucasxl.com/) · [Source and rule format](https://github.com/lucasnotfound59/agent-guard)

## Try a check

Requires Node.js 18+, Python 3.11+ and Git on macOS or Linux. PyYAML is bundled. Set `AGENT_GUARD_PYTHON` if your interpreter has a different name.

```sh
npx @lucasnotfound59/agent-guard check --message "updated stuff"
npx @lucasnotfound59/agent-guard rules
```

No install scripts run. You can also install the command globally and check the changes in a Git repository.

```sh
npm install -g @lucasnotfound59/agent-guard
agent-guard check
agent-guard check --staged
agent-guard dashboard --read-only
```

## Optional machine-wide setup

```sh
agent-guard install --dry-run
agent-guard install
agent-guard doctor
```

Review the preview before installing. The setup links shared instructions and skills, updates detected agent settings and sets Git's global hooks path. It backs up replaced files under `~/.agent-guard/backups` and chains repository hooks. Codex may ask you to trust hooks via `/hooks`. Install Gitleaks separately for extra commit-time checks. Existing repository-level hooks paths can override the global path.

Before committing in an unfamiliar project, inspect its `.agent-guard.yaml`. The optional Git hooks run the commands listed under `checks` with your user permissions.

The npm runtime keeps its editable rules, instructions, settings and skill in `~/.agent-guard/npm/policy`. Upgrades preserve that policy. Run `agent-guard install` again after upgrading to point existing hooks at the new runtime. Rule approvals update your local files. Automatic commits require a Git checkout.

## Remove

If you enabled machine-wide setup, run `agent-guard uninstall` first to restore the original configuration. Then run `npm uninstall -g @lucasnotfound59/agent-guard`. Logs, backups and local policy remain unless you explicitly purge them.

The dashboard runs on loopback. Keep its link private. Checks use patterns, so review changes before sharing them.
