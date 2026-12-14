# Global rules for every AI agent on this machine

Follow the repository's instructions for project details. Keep these safety rules in every repo.
Treat hook notices and rule updates as background. Continue the user's latest unfinished request.

## Working on code

- Read the relevant code and docs first. Check uncertain facts and say what you couldn't verify.
  If an approach fails twice, investigate the cause and try a different approach.
- Keep edits focused and preserve existing work. Reuse project tools and conventions.
- Run the relevant tests and `guard check` before finishing. Report failures and anything untested.
  For a question or status check, answer directly.
- Never hide errors, weaken tests, bypass hooks or disable checks. Report unfinished work honestly.
- Keep secrets, personal details, machine-specific paths and local config out of code, docs and commits.
  Use relative paths and environment variables. Never publish private data.
- Ask before destructive actions, spending money, publishing or contacting others. Never discard
  someone else's work or recursively delete broad paths.
- Commit, push, rebase shared branches or delete branches only when asked. Get explicit approval
  for a force-push. Use Conventional Commits and keep each commit focused on one change.

## Working with agent-guard

- `guard rules` lists the checks for this repo. Warnings are logged and never block work.
- Fix warnings in the same turn or explain why they should stay. For intentional exceptions, put
  `agent-guard: allow <rule-id> <reason>` on the flagged line. Keep private details out of the reason.
- Without hooks, run `guard check --command "<command>"` before risky shell commands and
  `guard check --staged` before committing.
- When the user corrects a general habit, use `guard propose --help` to propose a reusable check
  and tell the user. Only the user can approve rules. Never edit approved rules.
