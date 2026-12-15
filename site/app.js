'use strict';

const one = selector => document.querySelector(selector);
const all = selector => [...document.querySelectorAll(selector)];
const menu = one('#menu');
function showMenu(open) {
  one('#nav-links').classList.toggle('open', open);
  menu.setAttribute('aria-expanded', String(open));
  if (open) one('#nav-links a').focus({ preventScroll: true });
}
menu.addEventListener('click', () => showMenu(menu.getAttribute('aria-expanded') !== 'true'));
document.addEventListener('click', e => {
  if (!menu.contains(e.target)) showMenu(false);
});
document.addEventListener('focusin', e => {
  if (!e.target.closest('nav')) showMenu(false);
});
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && menu.getAttribute('aria-expanded') === 'true') {
    showMenu(false);
    menu.focus();
  }
});

const copyIcon = '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"><rect x="8" y="8" width="13" height="13" rx="2"/><path d="M15 5V4a2 2 0 0 0-2-2H4a2 2 0 0 0-2 2v9a2 2 0 0 0 2 2h1"/></svg>';
const doneIcon = '<svg aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"><path d="m3 12 6 6L21 6"/></svg>';
for (const button of all('.copy')) {
  button.innerHTML = copyIcon;
  let timer;
  button.addEventListener('click', async () => {
    const code = button.parentElement.querySelector('code');
    clearTimeout(timer);
    try {
      await navigator.clipboard.writeText(code.textContent);
      button.dataset.state = 'Copied!';
      button.innerHTML = doneIcon;
    } catch {
      const selection = window.getSelection();
      selection.selectAllChildren(code);
      button.dataset.state = 'Selected — copy manually';
    }
    one('#announce').textContent = button.dataset.state;
    timer = setTimeout(() => {
      delete button.dataset.state;
      button.innerHTML = copyIcon;
      one('#announce').textContent = '';
    }, 2100);
  });
}

// Highlight the section currently below the sticky header.
const navLinks = all('.links a[href^="#"]');
function updateSection() {
  const top = Math.max(128, innerHeight * .28);
  const current = navLinks.filter(a => one(a.hash).getBoundingClientRect().top <= top).pop();
  for (const a of navLinks) {
    if (a === current) a.setAttribute('aria-current', 'location');
    else a.removeAttribute('aria-current');
  }
}
addEventListener('scroll', updateSection, { passive: true });
addEventListener('resize', updateSection);
updateSection();

const rules = [
  ['no-secrets','hard','code','Secrets in new code',
    'A credential added to a file can end up in Git history, forks, and backups.',
    'Load it from an environment variable or a local file that Git ignores. Sensitive warnings hide the matched text.'],
  ['no-destructive-git','hard','commands','Commands that discard Git history or local work',
    'A forced push or a hard reset may overwrite changes that someone still needs.',
    'Inspect the diff first. Save work before switching branches and prefer a new commit when correcting a mistake.'],
  ['no-ts-any','soft','code','Unchecked TypeScript values',
    'An explicit any can conceal a mismatch between what a caller returns and what the code uses.',
    'Use a specific type, a generic, or unknown with a type guard.'],
  ['conventional-commits','hard','commits','Unclear commit subjects',
    'A predictable subject makes changes easier to find in history and release notes.',
    'Start with the change type and an optional scope, then explain the change. For example, “fix(ui): keep the menu open”.'],
  ['no-env-files','hard','code','Local settings and credentials in a change',
    'Files such as .env and private keys can contain data that belongs on one machine.',
    'Leave these paths out of the commit. Share an example file containing safe sample values instead.'],
  ['no-focused-tests','hard','code','Tests that run in isolation',
    'A focused test can make the suite look healthy when most tests did not run.',
    'Remove the focus marker and run the complete suite before committing.'],
  ['no-dangerous-rm','hard','commands','Broad recursive deletions',
    'An overly broad target can erase an entire project or home directory.',
    'Inspect the exact paths first and limit removal to the intended files or directory.'],
  ['no-hook-bypass','hard','commands','Commands that skip Git hooks',
    'Skipping hooks can hide problems from the person reviewing a change.',
    'Keep the normal checks enabled. Resolve warnings or explain why an exception is necessary.'],
  ['no-hardcoded-home-path','hard','code','Machine-specific home paths',
    'A personal directory path breaks on another machine and can expose a username.',
    'Use a project-relative path, an environment variable, or a home directory helper.'],
  ['no-conflict-markers','hard','code','Unresolved merge markers',
    'An unfinished merge leaves competing versions in the same file.',
    'Resolve the differences, remove the markers, and check the resulting code.'],
  ['large-commit','soft','commits','Changes that are difficult to review',
    'A large diff can hide unrelated changes and make reversions difficult.',
    'Split the work into focused commits. The default threshold is over 30 files or 1,000 added lines.'],
  ['no-check-suppression','soft','code','Silenced lint and type checks',
    'A broad suppression can hide the next error as well as the current one.',
    'Correct the underlying issue or document a narrowly scoped exception.'],
  ['no-placeholder-stubs','soft','code','Incomplete implementations',
    'A temporary return value or unfinished stub can look like a working feature.',
    'Complete the behavior or clearly report what remains unfinished.'],
  ['no-silenced-errors','soft','code','Errors that disappear in empty handlers',
    'An empty handler obscures the cause of a later failure.',
    'Recover explicitly, log useful context, or let the caller handle the error.'],
  ['no-skipped-tests','soft','code','Disabled or skipped tests',
    'Skipping a failing check can leave a regression undetected.',
    'Fix the behavior or the test. Document any temporary exception with a reason and a tracking issue.'],
  ['no-stray-console-log','soft','code','Debug output left in application code',
    'Temporary console output clutters logs and can expose internal data.',
    'Remove debugging calls or use the project logger at an appropriate level.']
];
const guide = new Map(rules.map(([id, severity, category, title, why, fix]) =>
  [id, { severity, category, title, why, fix }]));
const list = one('#rule-list');
const search = one('#search');
const more = one('#more');
let group = 'all';
let expanded = false;
one('#all-count').textContent = rules.length;
function element(tag, text = '', className = '') {
  const node = document.createElement(tag);
  node.className = className;
  node.textContent = text;
  return node;
}
const entries = rules.map(([id, severity, category, title, why, fix]) => {
  const row = element('details');
  row.id = 'rule-' + id;
  const header = element('summary');
  header.append(element('code', id), element('span', title, 'rule-title'), element('span', severity, 'tag ' + severity));
  const description = element('div', '', 'rule-body');
  for (const [label, content] of [['Why it matters', why], ['How to fix it', fix]]) {
    const p = element('p');
    p.append(element('b', label), content);
    description.append(p);
  }
  const actions = element('div', '', 'rule-actions');
  const sample = element('a', 'Try in playground →');
  sample.href = '#playground';
  sample.dataset.sample = id;
  const source = element('a', 'View YAML ↗');
  source.href = 'https://github.com/lucasnotfound59/agent-guard/blob/main/rules/active/' + id + '.yaml';
  actions.append(sample, source);
  row.append(header, description, actions);
  return {row, category, text: [id, title, severity, why, fix].join(' ').toLowerCase()};
});
list.replaceChildren(...entries.map(e => e.row));
function filter() {
  const query = search.value.trim().toLowerCase();
  const limit = group === 'all' && !query && !expanded ? 6 : Infinity;
  let count = 0;
  for (const entry of entries) {
    const match = (group === 'all' || entry.category === group) && entry.text.includes(query);
    if (match) count++;
    entry.row.hidden = !match || count > limit;
    if (entry.row.hidden) entry.row.open = false;
  }
  one('.empty').hidden = count !== 0;
  one('#count').textContent = count + (count === 1 ? ' rule' : ' rules') + ' found';
  more.hidden = group !== 'all' || !!query || count <= 6;
  more.textContent = expanded ? 'Show fewer rules ↑' : 'Show all ' + count + ' rules ↓';
  more.setAttribute('aria-expanded', String(expanded));
}
function setGroup(value) {
  group = value;
  expanded = false;
  for (const b of all('[data-group]')) b.setAttribute('aria-pressed', String(b.dataset.group === value));
  filter();
}
for (const b of all('[data-group]')) b.addEventListener('click', () => setGroup(b.dataset.group));
search.addEventListener('input', filter);
one('#reset').addEventListener('click', () => {
  search.value = '';
  setGroup('all');
  search.focus();
});
more.addEventListener('click', () => {
  expanded = !expanded;
  filter();
  if (!expanded) one('#rules').scrollIntoView();
});
filter();

function revealRule() {
  const id = location.hash.slice(1);
  if (!id.startsWith('rule-')) return;
  const match = entries.find(entry => entry.row.id === id);
  if (!match) return;
  search.value = '';
  setGroup('all');
  expanded = true;
  filter();
  match.row.open = true;
  match.row.querySelector('summary').focus({ preventScroll: true });
  match.row.scrollIntoView({ block: 'center' });
}
addEventListener('hashchange', revealRule);
revealRule();
