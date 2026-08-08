// 5. THEME
// ---------------------------------------------------------------------------
const Theme = {
  load() {
    const t = localStorage.getItem(THEME_KEY) || 'dark';
    Theme.set(t);
  },
  set(name) {
    if (!['dark', 'light', 'accent'].includes(name)) name = 'dark';
    document.documentElement.dataset.theme = name;
    localStorage.setItem(THEME_KEY, name);
  },
  cycle() {
    const order = ['dark', 'light', 'accent'];
    const cur = document.documentElement.dataset.theme || 'dark';
    const next = order[(order.indexOf(cur) + 1) % order.length];
    Theme.set(next);
    toast(`Theme: ${next}`, 'info');
  },
};

// ---------------------------------------------------------------------------
