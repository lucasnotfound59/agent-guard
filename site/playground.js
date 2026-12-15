'use strict';

// Keep draft text in memory only. The worker receives it locally and returns rule IDs and line numbers.
const sample = one('#sample');
const filename = one('#filename');
const results = one('#findings');
const state = one('#check-state');
const apply = one('#toggle-fix');
const tabs = all('[data-example]');
const drafts = new Map();
const saved = new Map();
const draftButton = one('#draft');
const defaults = {edit: 'no-ts-any', command: 'no-destructive-git', commit: 'conventional-commits'};
const modes = {
  edit: ['Code to check', 'Type a code snippet here…', 'Added lines'],
  command: ['Shell command to check', 'Type a shell command here…', 'Shell command'],
  commit: ['Commit message to check', 'Type a commit subject here…', 'Commit message']
};
let examples;
let activeId;
let worker;
let ticket = 0;
let timer;
let timeout;

function restore(ex) {
  return { path: ex.path, text: ex.before.repeat(ex.repeat || 1) };
}
function isSample(ex, draft) {
  return (draft.path === ex.path && draft.text === restore(ex).text) ||
    (draft.path === (ex.afterPath || ex.path) && draft.text === ex.after);
}
function unchanged(ex) {
  return sample.value === restore(ex).text && filename.value === ex.path;
}
function fixed(ex) {
  return sample.value === ex.after && filename.value === (ex.afterPath || ex.path);
}

function position() {
  const start = sample.value.slice(0, sample.selectionStart);
  one('#cursor').textContent = 'Ln ' + start.split('\n').length + ', Col ' + (start.length - start.lastIndexOf('\n'));
}

const syntax = one('#syntax');
const gutter = one('#gutter');
function syncScroll() {
  gutter.scrollTop = syntax.scrollTop = sample.scrollTop;
  syntax.scrollLeft = sample.scrollLeft;
}

// Highlight with text nodes only. Pasted markup always stays literal text.
function paint(hits) {
  const rows = sample.value.split('\n');
  const rich = rows.length <= 120 && sample.value.length <= 6000 && sample.value.length > 0;
  sample.classList.toggle('rich', rich);
  syntax.replaceChildren();
  if (!rich) return;
  const warnings = new Set(hits.map(f => f.line || 1));
  const fragment = document.createDocumentFragment();
  const token = /("(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|\/\/.*|#.*|\b(?:type|import|export|const|let|var|function|return|from|def|try|except|raise|pass|true|false|True|False|git|rm)\b|\b(?:any|number|string|boolean|[A-Z][\w]*)\b|\b\w+(?=\()|--?[\w-]+)/g;
  rows.forEach((line, i) => {
    const row = element('span', '', warnings.has(i + 1) ? 'line flagged' : 'line');
    const parts = line.split(token);
    parts.forEach((part, n) => {
      if (n % 2 === 0) { row.append(part); return; }
      const style = /^["']/.test(part) ? 'str' : /^[/#]/.test(part) ? 'comment'
        : /^(?:any|number|string|boolean|[A-Z])/.test(part) ? 'type'
        : (parts[n + 1] || '').startsWith('(') ? 'call' : 'keyword';
      row.append(element('span', part, style));
    });
    if (!line) row.append(' ');
    fragment.append(row);
  });
  syntax.append(fragment);
  syncScroll();
}

function measure() {
  const n = sample.value.split('\n').length;
  gutter.textContent = Array.from({length: n}, (_, i) => i + 1).join('\n');
  paint([]);
  position();
}

function setResultState(label, type) {
  state.textContent = label;
  state.dataset.state = type;
}

function message(title, text, kind = 'neutral') {
  const box = element('div', '', 'message ' + kind);
  box.append(element('span', kind === 'clean' ? '✓' : '›', 'message-icon'),
    element('strong', title), element('p', text));
  results.replaceChildren(box);
}

function failure(explanation) {
  setResultState('Unavailable', 'offline');
  message('Check unavailable', explanation);
  apply.hidden = true;
}

function render(hits) {
  const ex = examples.get(activeId);
  paint(hits);
  if (!hits.length) {
    const empty = !sample.value.trim();
    setResultState(empty ? 'Ready' : 'No warnings', empty ? 'idle' : 'clean');
    if (empty) message('Ready when you are', 'Type in the editor or reset the sample to try a check.');
    else message('No matching warnings', 'This input passed the applicable built-in checks.', 'clean');
  } else {
    setResultState(hits.length + (hits.length === 1 ? ' warning' : ' warnings'), 'warn');
    const grouped = new Map();
    for (const hit of hits) {
      if (!grouped.has(hit.id)) grouped.set(hit.id, []);
      if (hit.line) grouped.get(hit.id).push(hit.line);
    }
    const cards = [];
    for (const [id, numbers] of grouped) {
      const rule = guide.get(id);
      const card = element('article', '', 'finding ' + rule.severity);
      const top = element('div', '', 'finding-head');
      const link = element('a', id + ' ↘');
      link.href = '#rule-' + id;
      link.setAttribute('aria-label', 'Read the ' + id + ' rule');
      top.append(element('span', '!', 'alert-icon'), link);
      if (numbers.length) {
        const target = element('button', 'Line ' + numbers[0] + (numbers.length > 1 ? ' +' + (numbers.length - 1) : ''));
        target.title = 'Select the first flagged line';
        target.addEventListener('click', () => {
          const lines = sample.value.split('\n');
          const n = numbers[0] - 1;
          const start = lines.slice(0, n).join('\n').length + (n > 0 ? 1 : 0);
          sample.focus();
          sample.setSelectionRange(start, start + lines[n].length);
          sample.scrollTop = Math.max(0, n - 1) * parseFloat(getComputedStyle(sample).lineHeight);
          position();
        });
        top.append(target);
      }
      card.append(top, element('strong', rule.title), element('p', rule.fix));
      cards.push(card);
    }
    results.replaceChildren(...cards);
  }
  apply.disabled = false;
  apply.hidden = !(unchanged(ex) || fixed(ex));
  apply.textContent = fixed(ex) ? 'Undo fix ↶' : 'Apply example fix →';
}

function analyze() {
  if (!examples) return;
  const ex = examples.get(activeId);
  const input = {mode: ex.mode, path: filename.value, text: sample.value, ticket: ++ticket};
  drafts.set(activeId, {path: input.path, text: input.text});
  clearTimeout(timer);
  clearTimeout(timeout);
  apply.hidden = !isSample(ex, input);
  apply.disabled = true;
  if (ex.mode === 'edit' && !input.path.trim()) {
    setResultState('File path needed', 'idle');
    message('Choose a file path', 'Add a filename and extension so the correct rules can run.');
    return;
  }
  timer = setTimeout(() => {
    try {
      if (!worker) {
        worker = new Worker('checker.mjs?v=f747e0a32750', { type: 'module' });
        worker.onerror = () => {
          clearTimeout(timeout);
          worker.terminate();
          worker = null;
          failure('Reload the page or run the CLI in your project.');
        };
        worker.onmessage = ({ data }) => {
          if (data.ticket !== ticket) return;
          clearTimeout(timeout);
          if (data.error) failure('Could not load the rule patterns. Reload to try again.');
          else render(data.hits);
        };
      }
      worker.postMessage(input);
      timeout = setTimeout(() => {
        worker.terminate();
        worker = null;
        failure('The check took too long. Try a shorter example.');
      }, 5000);
    } catch {
      failure('Your browser could not start the local checker. Try the CLI instead.');
    }
  }, 90);
}

function show(id, reset = false) {
  if (!examples) return;
  activeId = id;
  const ex = examples.get(id);
  const mode = ex.mode;
  const [label, hint, language] = modes[mode];
  const previous = drafts.get(id);
  if (reset && previous && !isSample(ex, previous)) saved.set(id, previous);
  const draft = reset ? restore(ex) : (previous || restore(ex));
  draftButton.hidden = !saved.has(id);
  defaults[mode] = id;
  for (const tab of tabs) tab.setAttribute('aria-pressed', String(tab.dataset.example === mode));
  one('#file-control').hidden = mode !== 'edit';
  one('#input-type').hidden = mode === 'edit';
  one('#input-type').textContent = language;
  one('#language').textContent = language;
  sample.setAttribute('aria-label', label);
  sample.placeholder = hint;
  filename.value = draft.path;
  sample.value = draft.text;
  sample.setSelectionRange(0, 0);
  sample.scrollTop = sample.scrollLeft = 0;
  measure();
  analyze();
}

function start(data) {
  examples = new Map(data.map(ex => [ex.id, ex]));
  for (const tab of tabs) tab.addEventListener('click', () => show(defaults[tab.dataset.example]));
  for (const link of all('[data-sample]')) {
    link.addEventListener('click', () => {
      show(link.dataset.sample, true);
      one('#play-title').focus({preventScroll: true});
    });
  }
  sample.addEventListener('input', () => { measure(); analyze(); });
  sample.addEventListener('scroll', syncScroll);
  for (const event of ['keyup', 'click', 'select']) sample.addEventListener(event, position);
  filename.addEventListener('input', analyze);
  draftButton.addEventListener('click', () => {
    drafts.set(activeId, saved.get(activeId));
    saved.delete(activeId);
    show(activeId);
    sample.focus();
  });
  one('#clear').addEventListener('click', () => {
    sample.value = '';
    sample.focus();
    measure();
    analyze();
  });
  one('#reset-example').addEventListener('click', () => show(activeId, true));
  apply.addEventListener('click', () => {
    const ex = examples.get(activeId);
    if (fixed(ex)) show(activeId, true);
    else if (unchanged(ex)) {
      drafts.set(activeId, {text: ex.after, path: ex.afterPath || ex.path});
      show(activeId);
    }
  });
  show(defaults.edit);
}
fetch('examples.json?v=87e59de02ea8').then(response => response.json()).then(start).catch(() => {
  failure('The examples could not load. Refresh the page to try again.');
});
