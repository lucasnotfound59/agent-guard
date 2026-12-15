// The worker reports rule IDs and line numbers only. No source text is returned.
export function compile(data) {
  return data.map(rule => {
    const result = { ...rule };
    for (const key of ['apply', 'exclude', 'paths', 'exceptions']) {
      result[key] = (rule[key] || []).map(s => new RegExp(s));
    }
    for (const key of ['patterns', 'allow']) {
      result[key] = (rule[key] || []).map(([s, flags]) => new RegExp(s, flags));
    }
    return result;
  });
}

const matches = (patterns, value) => patterns.some(pattern => pattern.test(value));
const allowed = (id, line) => line.match(/agent-guard:\s*allow\s+([a-z0-9-]+)/)?.[1] === id;

export function check(rules, { mode, text, path = '' }) {
  const filename = path.trim().replaceAll('\\', '/').replace(/^(?:\.\/)+/, '');
  const lines = text.split(/\r\n?|\n/);
  if (lines.at(-1) === '') lines.pop();
  const results = [];
  for (const rule of rules) {
    const { id, kind, patterns, allow } = rule;
    if (mode === 'command') {
      if (kind === 'command-forbidden' && matches(patterns, text) && !matches(allow, text) && !allowed(id, text)) {
        results.push({ id });
      }
    } else if (mode === 'commit') {
      if (kind !== 'commit-message') continue;
      const subject = lines.map(s => s.trim()).find(s => s && !s.startsWith('#'));
      if (subject && !matches(allow, subject) && !matches(patterns, subject)) results.push({ id });
    } else if (mode === 'edit' && !matches(rule.exclude, filename)) {
      if (kind === 'path-forbidden' && matches(rule.paths, filename) && !matches(rule.exceptions, filename)) {
        results.push({ id });
      }
      if (kind === 'diff-size' && lines.length > rule.maxLines) results.push({ id });
      if (kind !== 'added-line-forbidden' || (rule.apply.length && !matches(rule.apply, filename))) continue;
      let single = false;
      lines.forEach((line, i) => {
        if (!matches(patterns, line) || matches(allow, line)) return;
        single = true;
        if (!allowed(id, line)) results.push({ id, line: i + 1 });
      });
      if (rule.multiline && !single && matches(patterns, lines.join('\n'))) results.push({ id });
    }
  }
  return results.sort((a, b) => (a.line || 0) - (b.line || 0));
}

if (typeof self !== 'undefined') {
  const ready = fetch('./patterns.json?v=03a7306c3a60').then(res => res.json()).then(compile);
  self.onmessage = async ({ data }) => {
    try {
      const rules = await ready;
      self.postMessage({ ticket: data.ticket, hits: check(rules, data) });
    } catch {
      self.postMessage({ ticket: data.ticket, error: true });
    }
  };
}
