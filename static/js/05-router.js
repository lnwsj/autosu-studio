// 6. VIEW ROUTER (hash-based)
// ---------------------------------------------------------------------------
const Router = {
  routes: {
    '#/gallery': 'view-gallery',
    '#/showcase': 'view-showcase',
    '#/dashboard': 'view-dashboard',
    '#/new': 'view-new',
    '#/jobs': 'view-jobs',
    '#/jobs/': 'view-jobs',
    '#/history': 'view-history',
    '#/normalize': 'view-normalize',
    '#/settings': 'view-settings',
    '#/developer': 'view-developer',
    '#/timeline': 'view-timeline',
  },
  init() {
    window.addEventListener('hashchange', Router.go);
    document.addEventListener('click', (e) => {
      const a = e.target.closest('a[href^="#/"]');
      if (a) {
        e.preventDefault();
        location.hash = a.getAttribute('href');
      }
      const back = e.target.closest('[data-route]');
      if (back) {
        e.preventDefault();
        location.hash = `#/${back.dataset.route}`;
      }
    });
  },
  go() {
    const hash = location.hash || '#/gallery';
    if (hash.startsWith('#/jobs/') && hash !== '#/jobs/' && hash.length > 7) {
      const jobId = hash.substring(7);
      showView('view-job-detail');
      JobDetail.open(jobId);
      Router.activateNav(null);
      return;
    }
    const viewId = Router.routes[hash] || 'view-new';
    showView(viewId);
    Store.currentView = viewId;
    Router.activateNav(hash);
    // Lazy-load
    if (viewId === 'view-jobs') JobsList.refresh();
    if (viewId === 'view-timeline') TimelinePage.init();
    if (viewId === 'view-settings') SettingsPage.refresh();
    if (viewId === 'view-developer') DeveloperPage.refresh();
    if (viewId === 'view-history') HistoryPage.refresh();
    if (viewId === 'view-normalize') NormalizePage.refresh();
    if (viewId === 'view-dashboard') DashboardPage.refresh();
    if (viewId === 'view-showcase') GalleryPage.refresh();
    // Re-apply i18n on view change (in case dynamic content)
    applyTranslations();
  },
  activateNav(hash) {
    $$('.nav-link').forEach((a) => {
      const route = a.dataset.route;
      a.classList.toggle('active', `#/${route}` === hash);
    });
  },
};

function showView(id) {
  $$('.view').forEach((v) => v.classList.add('hidden'));
  const el = document.getElementById(id);
  if (el) el.classList.remove('hidden');
}

// ---------------------------------------------------------------------------
