#!/usr/bin/env node
'use strict';

const { spawnSync } = require('node:child_process');
const { join } = require('node:path');

const override = process.env.AGENT_GUARD_PYTHON;
const candidates = override ? [override] : ['python3', 'python3.14', 'python3.13', 'python3.12', 'python3.11', 'python'];
const args = process.argv.slice(2);
const python = candidates.find(bin =>
  spawnSync(bin, ['-I', '-S', '-c', 'import sys; sys.exit(sys.version_info < (3, 11))'], { stdio: 'ignore' }).status === 0
);

function fail(reason) {
  // Even an unavailable interpreter must never block an editor or a commit.
  if (args[0] === 'git') return;
  if (args[0] === 'hook') {
    const format = args[args.indexOf('--format') + 1];
    if (['gemini', 'cursor', 'copilot'].includes(format)) process.stdout.write('{}');
    if (format === 'generic') process.stdout.write('{"agent":"","user":""}');
    return;
  }
  process.stderr.write('agent-guard: ' + reason + '\n');
  process.exitCode = 1;
}

if (!python) {
  fail('Python 3.11+ is required. Install Python or set AGENT_GUARD_PYTHON to its executable.');
} else {
  const result = spawnSync(python, ['-I', '-S', '-B', join(__dirname, 'launch.py'), ...args], { stdio: 'inherit' });
  if (result.error) fail(result.error.message);
  else if (result.signal) process.kill(process.pid, result.signal);
  else process.exitCode = result.status;
}
