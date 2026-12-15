// Apply the preferred palette before the first paint. The theme is the only saved setting.
(() => {
  const system = matchMedia('(prefers-color-scheme: dark)');
  const key = 'agent-guard-theme';
  let preference;
  try {
    preference = localStorage.getItem(key);
  } catch {
    preference = null;
  }
  function render() {
    const dark = preference ? preference === 'dark' : system.matches;
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    document.querySelector('meta[name="theme-color"]').content = dark ? '#0a1022' : '#ffffff';
    const toggle = document.querySelector('#theme');
    if (toggle) {
      const label = toggle.querySelector('span');
      if (label) label.textContent = dark ? 'Light' : 'Dark';
      toggle.title = dark ? 'Switch to light theme' : 'Switch to dark theme';
      toggle.setAttribute('aria-label', toggle.title);
    }
  }
  render();
  system.addEventListener('change', render);
  document.addEventListener('DOMContentLoaded', () => {
    render();
    document.querySelector('#theme').addEventListener('click', () => {
      preference = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
      render();
      try {
        localStorage.setItem(key, preference);
      } catch {
        // Storage can be unavailable in a private tab. Keep the in-memory choice.
        document.querySelector('#announce').textContent = 'Theme changed for this tab.';
      }
    });
  });
})();
