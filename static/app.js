/* =====================================================================
   AutoSu Studio — vanilla JS frontend
   ===================================================================== */

// ---------------------------------------------------------------------------
// 1. CONFIG & STATE
// ---------------------------------------------------------------------------
const API = window.location.origin;
const WS_URL = (window.location.protocol === 'https:' ? 'wss://' : 'ws://') + window.location.host;
const LS_KEY = 'autosu_auth_v1';
const THEME_KEY = 'autosu_theme_v1';

const Store = {
  user: null,
  accessToken: null,
  refreshToken: null,
  currentView: 'new',
  templates: [],
  defaults: null,
  // Active upload tracking
  activeUpload: null,  // { upload_id, filename, size, file, xhr }
  selectedTemplate: 'yellow_pop',
  // Rate limit state — refreshed after every upload, polled on app boot
  rateLimit: { tier: 'guest', limit: 20, used: 0, remaining: 20, allowed: true, resets_at: '' },
};

// ---------------------------------------------------------------------------
// 2. UTILITIES
// ---------------------------------------------------------------------------
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

const fmt = {
  bytes(n) {
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    if (n < 1024 * 1024 * 1024) return `${(n / 1024 / 1024).toFixed(1)} MB`;
    return `${(n / 1024 / 1024 / 1024).toFixed(2)} GB`;
  },
  date(iso) {
    if (!iso) return '—';
    try {
      return new Date(iso).toLocaleString();
    } catch {
      return iso;
    }
  },
};

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// ---------------------------------------------------------------------------
// 2.5 DRAFTS — localStorage form state for new-job + normalize (Tier-1 #5)
// ---------------------------------------------------------------------------
// Empty form by default + "▶ Try sample" button (per HARD RULE).
// Drafts auto-save on change (debounced 500ms) and restore on page load.
// Cleared on successful submit or via "🗑 Clear draft" button.
const DRAFT_PREFIX = 'autosu_draft_v1_';
const DRAFT_MAX_AGE_MS = 7 * 24 * 3600 * 1000;  // 7 days

const Drafts = {
  // Save a form's state
  save(formId, state) {
    try {
      const key = DRAFT_PREFIX + formId;
      const payload = {
        ts: Date.now(),
        state: state || {},
      };
      localStorage.setItem(key, JSON.stringify(payload));
      Drafts._notifyChange(formId, 'saved');
      return true;
    } catch (e) {
      console.warn('Draft save failed:', e);
      return false;
    }
  },

  // Load a form's state, returns { state, ts, ageMs } or null
  load(formId) {
    try {
      const key = DRAFT_PREFIX + formId;
      const raw = localStorage.getItem(key);
      if (!raw) return null;
      const payload = JSON.parse(raw);
      if (!payload || typeof payload.ts !== 'number') return null;
      const ageMs = Date.now() - payload.ts;
      if (ageMs > DRAFT_MAX_AGE_MS) {
        // Expired - clean up silently
        localStorage.removeItem(key);
        return null;
      }
      return { state: payload.state || {}, ts: payload.ts, ageMs };
    } catch (e) {
      console.warn('Draft load failed:', e);
      return null;
    }
  },

  // Clear a form's draft
  clear(formId) {
    try {
      localStorage.removeItem(DRAFT_PREFIX + formId);
      Drafts._notifyChange(formId, 'cleared');
      return true;
    } catch (e) {
      return false;
    }
  },

  // Check if a draft exists
  has(formId) {
    return Drafts.load(formId) !== null;
  },

  // Debounced save (returns a function that schedules the save)
  debouncedSave(formId, getState, delay = 500) {
    if (Drafts._timers[formId]) clearTimeout(Drafts._timers[formId]);
    Drafts._timers[formId] = setTimeout(() => {
      Drafts.save(formId, getState());
    }, delay);
  },

  // Format age as human-readable string
  formatAge(ageMs) {
    if (ageMs < 60_000) return 'เมื่อกี้';
    if (ageMs < 3600_000) return `${Math.floor(ageMs / 60_000)} นาทีที่แล้ว`;
    if (ageMs < 86400_000) return `${Math.floor(ageMs / 3600_000)} ชม.ที่แล้ว`;
    return `${Math.floor(ageMs / 86400_000)} วันที่แล้ว`;
  },

  // Internal: notify UI listeners (used by indicator updates)
  _timers: {},
  _listeners: {},
  _notifyChange(formId, action) {
    (Drafts._listeners[formId] || []).forEach((cb) => {
      try { cb(action); } catch (e) { /* ignore */ }
    });
  },

  // Subscribe to draft changes (returns unsubscribe fn)
  onChange(formId, callback) {
    if (!Drafts._listeners[formId]) Drafts._listeners[formId] = [];
    Drafts._listeners[formId].push(callback);
    return () => {
      Drafts._listeners[formId] = Drafts._listeners[formId].filter((c) => c !== callback);
    };
  },
};

// Expose Drafts globally for E2E tests
window.Drafts = Drafts;

// ---------------------------------------------------------------------------
// 3. API CLIENT (with auto-refresh)
// ---------------------------------------------------------------------------
// Expose to window for E2E tests
window.__autosu_api = null;  // set at end of script
async function api(method, path, body = null, options = {}) {
  const url = path.startsWith('http') ? path : `${API}${path}`;
  const init = { method, headers: { ...(options.headers || {}) } };
  if (Store.accessToken && !options.noAuth) {
    init.headers['Authorization'] = `Bearer ${Store.accessToken}`;
  }
  let payload = body;
  if (body && !(body instanceof FormData) && typeof body !== 'string') {
    init.headers['Content-Type'] = 'application/json';
    payload = JSON.stringify(body);
  } else if (body instanceof FormData) {
    payload = body;
  }
  init.body = payload;
  let resp = await fetch(url, init);
  // Auto-refresh on 401 (only once, only if we have a refresh token)
  if (resp.status === 401 && Store.refreshToken && !options._retried) {
    const refreshed = await tryRefresh();
    if (refreshed) {
      return api(method, path, body, { ...options, _retried: true });
    } else {
      Auth.logout();
      throw new ApiError(401, 'unauthorized');
    }
  }
  if (!resp.ok) {
    let detail = `${resp.status}`;
    let detailObj = null;
    try {
      const data = await resp.json();
      detailObj = data;
      detail = data.detail ?? data.message ?? JSON.stringify(data);
    } catch {}
    const err = new ApiError(resp.status, detail);
    err.detail = detailObj;
    // Special: 429 daily-limit — surface a friendly toast + update Store
    if (resp.status === 429 && detailObj && (detailObj.error === 'daily_limit_reached' || (typeof detailObj === 'object' && detailObj.detail && detailObj.detail.error === 'daily_limit_reached'))) {
      // FastAPI wraps our detail inside {detail: {...}} when raised as HTTPException
      const inner = detailObj.detail || detailObj;
      if (inner.limit !== undefined) {
        Store.rateLimit = {
          tier: inner.tier || 'guest',
          limit: inner.limit,
          used: inner.used,
          remaining: inner.remaining,
          allowed: false,
          resets_at: inner.resets_at || '',
        };
      }
      UIRateLimit.showLimitHit(inner);
    }
    throw err;
  }
  const ct = resp.headers.get('content-type') || '';
  if (ct.includes('application/json')) {
    return resp.json();
  }
  return resp;
}

class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

async function tryRefresh() {
  if (!Store.refreshToken) return false;
  try {
    const resp = await fetch(`${API}/api/auth/refresh`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ refresh_token: Store.refreshToken }),
    });
    if (!resp.ok) return false;
    const data = await resp.json();
    Store.accessToken = data.access_token;
    // Note: refresh endpoint currently only returns access_token; we keep the
    // existing refresh_token unless server rotates (TODO).
    Auth.persist();
    return true;
  } catch {
    return false;
  }
}

// ---------------------------------------------------------------------------
// 4. AUTH MODULE
// ---------------------------------------------------------------------------
const Auth = {
  load() {
    try {
      const raw = localStorage.getItem(LS_KEY);
      if (raw) {
        const data = JSON.parse(raw);
        Store.user = data.user || null;
        // Support both naming conventions (API returns access_token, some legacy uses accessToken)
        Store.accessToken = data.access_token || data.accessToken || null;
        Store.refreshToken = data.refresh_token || data.refreshToken || null;
      }
    } catch {}
  },
  persist() {
    localStorage.setItem(
      LS_KEY,
      JSON.stringify({
        user: Store.user,
        accessToken: Store.accessToken,
        refreshToken: Store.refreshToken,
      })
    );
  },
  setSession(pair) {
    Store.user = pair.user;
    Store.accessToken = pair.access_token;
    Store.refreshToken = pair.refresh_token;
    Auth.persist();
  },
  async register(email, password, displayName) {
    const data = await api('POST', '/api/auth/register', {
      email, password, display_name: displayName || '',
    }, { noAuth: true });
    Auth.setSession(data);
    return data;
  },
  async login(email, password) {
    const data = await api('POST', '/api/auth/login', { email, password }, { noAuth: true });
    Auth.setSession(data);
    return data;
  },
  async logout() {
    const wasGuest = Store.user?.role === 'guest' || (Store.user?.email || '').includes('@anonymous.local');
    try {
      if (Store.refreshToken && !wasGuest) {
        await api('POST', '/api/auth/logout', { refresh_token: Store.refreshToken }, { noAuth: true });
      }
    } catch {}
    Store.user = null;
    Store.accessToken = null;
    Store.refreshToken = null;
    localStorage.removeItem(LS_KEY);
    if (wasGuest) {
      // For guest, signing out = creating a fresh guest (no real "logout")
      try {
        const data = await api('POST', '/api/auth/guest', null, { noAuth: true });
        Auth.setSession(data);
        await afterLogin();
        return;
      } catch (err) {
        console.warn('re-guest failed:', err);
      }
    }
    showAuthScreen();
  },
  async refreshMe() {
    const me = await api('GET', '/api/auth/me');
    Store.user = me;
    Auth.persist();
    return me;
  },
};

// ---------------------------------------------------------------------------
// 5. THEME
// ---------------------------------------------------------------------------
const Theme = {
  // All available themes
  ALL: [
    { id: 'dark',  name: 'Studio Yellow',   icon: '🌙', desc: 'Dark + Yellow (default)' },
    { id: 'light', name: 'Light',           icon: '☀️', desc: 'Light + Gold' },
    { id: 'pink',  name: 'Cinema Pink',     icon: '🎬', desc: 'Dark + Magenta (CapCut-style)' },
    { id: 'blue',  name: 'Cinema Blue',     icon: '🎞️', desc: 'Dark + Indigo (TikTok-style)' },
    { id: 'accent',name: 'Pink Accent',     icon: '🌸', desc: 'Dark + Pink accent' },
  ],
  load() {
    const t = localStorage.getItem(THEME_KEY) || 'dark';
    Theme.set(t);
  },
  set(name) {
    const valid = Theme.ALL.map(t => t.id);
    if (!valid.includes(name)) name = 'dark';
    document.documentElement.dataset.theme = name;
    localStorage.setItem(THEME_KEY, name);
    // Notify any theme picker UI
    document.dispatchEvent(new CustomEvent('theme:changed', { detail: { theme: name } }));
  },
  cycle() {
    const order = Theme.ALL.map(t => t.id);
    const cur = document.documentElement.dataset.theme || 'dark';
    const idx = order.indexOf(cur);
    const next = order[(idx + 1) % order.length];
    Theme.set(next);
    const t = Theme.ALL.find(x => x.id === next);
    toast(`Theme: ${t ? t.name : next}`, 'info');
  },
  showPicker() {
    // Tier B #3: Theme picker modal
    const cur = document.documentElement.dataset.theme || 'dark';
    const html = `
      <div class="theme-picker" role="dialog" aria-label="Choose theme">
        <div class="theme-picker-header">
          <h3>🎨 เลือก Theme</h3>
          <button class="theme-picker-close" aria-label="Close">×</button>
        </div>
        <div class="theme-picker-grid">
          ${Theme.ALL.map(t => `
            <button class="theme-picker-card ${t.id === cur ? 'active' : ''}" data-theme="${t.id}">
              <div class="theme-picker-swatch theme-swatch-${t.id}"></div>
              <div class="theme-picker-info">
                <div class="theme-picker-name">${t.icon} ${escapeHtml(t.name)}</div>
                <div class="theme-picker-desc">${escapeHtml(t.desc)}</div>
              </div>
            </button>
          `).join('')}
        </div>
      </div>
    `;
    // Use existing modal pattern if available
    const modal = document.createElement('div');
    modal.className = 'theme-picker-modal';
    modal.innerHTML = html;
    document.body.appendChild(modal);
    // Wire buttons
    modal.querySelectorAll('.theme-picker-card').forEach(btn => {
      btn.addEventListener('click', () => {
        const t = btn.dataset.theme;
        Theme.set(t);
        // Update active state
        modal.querySelectorAll('.theme-picker-card').forEach(c =>
          c.classList.toggle('active', c.dataset.theme === t));
        const theme = Theme.ALL.find(x => x.id === t);
        toast(`🎨 Theme: ${theme.name}`, 'success', 1500);
      });
    });
    // Close on X or backdrop
    const close = () => modal.remove();
    modal.querySelector('.theme-picker-close').addEventListener('click', close);
    modal.addEventListener('click', (e) => {
      if (e.target === modal) close();
    });
    // Close on Escape
    const onKey = (e) => {
      if (e.key === 'Escape') { close(); document.removeEventListener('keydown', onKey); }
    };
    document.addEventListener('keydown', onKey);
  },
};

// ---------------------------------------------------------------------------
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
    // Tier-2 #6: #/jobs/{id}/edit — Subtitle editor
    if (hash.match(/^#\/jobs\/[a-f0-9-]{36}\/edit$/i)) {
      const m = hash.match(/^#\/jobs\/([a-f0-9-]{36})\/edit$/i);
      if (m) {
        const jobId = m[1];
        showView('view-edit-cues');
        EditCuesPage.wireOnce();
        EditCuesPage.open(jobId);
        Router.activateNav(null);
        return;
      }
    }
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
// 7. AUTH SCREEN
// ---------------------------------------------------------------------------
function showAuthScreen() {
  $('#auth-screen').classList.remove('hidden');
  $('#app-shell').classList.add('hidden');
  $('#app-loading').classList.add('hidden');
}

function showApp() {
  $('#auth-screen').classList.add('hidden');
  $('#app-shell').classList.remove('hidden');
  $('#app-loading').classList.add('hidden');
  $('#user-email').textContent = Store.user?.email || '';
  // Show guest pill if user is anonymous
  const pill = $('#guest-pill');
  if (pill) {
    const isGuest = (Store.user?.email || '').includes('@anonymous.local') || Store.user?.role === 'guest';
    pill.classList.toggle('hidden', !isGuest);
  }
  // Hide Logout button for guest (they can just keep using the site)
  const logoutBtn = $('#btn-logout');
  if (logoutBtn && Store.user?.role === 'guest') {
    logoutBtn.textContent = '🚪 Sign up';
  } else if (logoutBtn) {
    logoutBtn.textContent = 'Logout';
  }
  Router.go();
}

function setupAuthScreen() {
  let mode = 'login';
  const setMode = (m) => {
    mode = m;
    $$('.auth-tab').forEach((t) => t.classList.toggle('active', t.dataset.tab === m));
    $('#auth-display-name-field').style.display = m === 'register' ? 'flex' : 'none';
    $('#auth-submit').textContent = m === 'register' ? 'Create Account' : 'Sign In';
    $('#auth-error').textContent = '';
    $('#auth-form').reset();
  };
  $$('.auth-tab').forEach((t) => t.addEventListener('click', () => setMode(t.dataset.tab)));
  // SSO button: redirect to Cutdee SSO login
  const ssoBtn = $('#auth-sso');
  if (ssoBtn) {
    ssoBtn.addEventListener('click', () => {
      ssoBtn.disabled = true;
      ssoBtn.textContent = '⏳ Redirecting to SSO…';
      // Redirect to backend /api/sso/login which forwards to cutdee-sso
      window.location.href = '/api/sso/login';
    });
  }
  // Guest button: instant anon access
  const guestBtn = $('#auth-guest');
  if (guestBtn) {
    guestBtn.addEventListener('click', async () => {
      guestBtn.disabled = true;
      guestBtn.textContent = '⏳ Creating…';
      $('#auth-error').textContent = '';
      try {
        const data = await api('POST', '/api/auth/guest', null, { noAuth: true });
        Auth.setSession(data);
        toast('Welcome, guest! Your jobs are saved.', 'success');
        await afterLogin();
      } catch (err) {
        $('#auth-error').textContent = err.message || 'Guest login failed';
        guestBtn.disabled = false;
        guestBtn.textContent = '🚀 Continue as Guest — no signup';
      }
    });
  }
  $('#auth-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const email = $('#auth-email').value.trim();
    const password = $('#auth-password').value;
    const displayName = $('#auth-display-name').value.trim();
    if (!email || !password) return;
    $('#auth-submit').disabled = true;
    $('#auth-error').textContent = '';
    try {
      if (mode === 'register') {
        await Auth.register(email, password, displayName);
        toast('Account created — welcome!', 'success');
      } else {
        await Auth.login(email, password);
        toast('Welcome back!', 'success');
      }
      await afterLogin();
    } catch (err) {
      $('#auth-error').textContent = err.message || 'Authentication failed';
    } finally {
      $('#auth-submit').disabled = false;
    }
  });
  setMode('login');
}

async function afterLogin() {
  try {
    await Auth.refreshMe();
  } catch {
    return showAuthScreen();
  }
  // Load templates + defaults
  try {
    const data = await api('GET', '/api/autosu/settings');
    Store.templates = data.templates || [];
    Store.defaults = data.settings || {};
    Store.selectedTemplate = Store.defaults.subtitle_template_id || 'yellow_pop';
  } catch (err) {
    console.error('Failed to load autosu settings:', err);
  }
  showApp();
  NewJobPage.renderTemplates();
  // Refresh rate-limit state in background
  UIRateLimit.refresh().catch(() => {});
}

// ---------------------------------------------------------------------------
// 7b. RATE LIMIT UI
// ---------------------------------------------------------------------------
const UIRateLimit = {
  async refresh() {
    try {
      const data = await api('GET', '/api/rate_limit', null, { noAuth: false });
      Store.rateLimit = {
        tier: data.tier,
        tier_label: data.tier_label,
        limit: data.limit,
        used: data.used,
        remaining: data.remaining,
        allowed: data.allowed,
        resets_at: data.resets_at,
      };
      this.render();
    } catch (e) {
      // Non-fatal — UI just won't show the badge
    }
  },

  render() {
    const rl = Store.rateLimit;
    if (!rl || rl.limit < 0) {
      // Unlimited tier — show small "Pro/Admin" badge
      this.hide();
      return;
    }
    const host = $('#upload-queue')?.parentElement || document.body;
    let badge = $('#rate-limit-badge');
    if (!badge) {
      badge = document.createElement('div');
      badge.id = 'rate-limit-badge';
      badge.className = 'rate-limit-badge';
      // Insert above the upload area
      const target = $('#upload-section') || $('main') || document.body;
      target.prepend(badge);
    }
    const pct = (rl.used / rl.limit) * 100;
    const danger = rl.remaining <= 0;
    const warn = rl.remaining <= 1 && !danger;
    badge.className = `rate-limit-badge ${danger ? 'is-danger' : warn ? 'is-warn' : ''}`;
    badge.innerHTML = `
      <div class="rlb-icon">${danger ? '🚫' : rl.tier === 'guest' ? '👤' : '🆓'}</div>
      <div class="rlb-text">
        <div class="rlb-line1">
          ${danger
            ? `ครบ ${rl.limit} คลิป/วันแล้ว — <a href="#" id="rlb-signup">สมัครสมาชิก</a> เพื่อใช้ไม่จำกัด`
            : `ใช้ไป <b>${rl.used}/${rl.limit}</b> คลิปวันนี้ (${rl.tier_label})`}
        </div>
        <div class="rlb-bar"><div class="rlb-bar-fill" style="width:${Math.min(pct, 100)}%;"></div></div>
      </div>
      <button class="rlb-close" title="ปิด">×</button>
    `;
    badge.style.display = 'flex';
    badge.querySelector('.rlb-close')?.addEventListener('click', () => this.hide());
    badge.querySelector('#rlb-signup')?.addEventListener('click', (e) => {
      e.preventDefault();
      // Switch to auth view
      document.querySelector('[data-view="auth"]')?.click();
    });
  },

  hide() {
    const badge = $('#rate-limit-badge');
    if (badge) badge.style.display = 'none';
  },

  showLimitHit(detail) {
    // Big modal toast — guest hit daily limit
    const isGuest = (detail.tier || 'guest') === 'guest';
    const html = `
      <div class="rl-modal-backdrop"></div>
      <div class="rl-modal">
        <div class="rl-modal-icon">🚫</div>
        <h2>ครบ ${detail.limit} คลิป/วันแล้ว</h2>
        <p>คุณใช้งานในฐานะ <b>Guest</b> ได้สูงสุด ${detail.limit} คลิปต่อวัน<br>
           <small>${detail.used}/${detail.limit} used today (resets ${detail.resets_at ? new Date(detail.resets_at).toLocaleString() : 'tomorrow'})</small></p>
        <div class="rl-modal-actions">
          <a href="#" id="rl-modal-signup" class="btn btn-primary">✨ สมัครสมาชิก — ใช้ไม่จำกัด</a>
          <button id="rl-modal-close" class="btn">ปิด</button>
        </div>
      </div>
    `;
    const wrap = document.createElement('div');
    wrap.id = 'rl-modal-host';
    wrap.innerHTML = html;
    document.body.appendChild(wrap);
    const close = () => wrap.remove();
    wrap.querySelector('#rl-modal-close').addEventListener('click', close);
    wrap.querySelector('.rl-modal-backdrop').addEventListener('click', close);
    wrap.querySelector('#rl-modal-signup').addEventListener('click', (e) => {
      e.preventDefault();
      close();
      document.querySelector('[data-view="auth"]')?.click();
    });
  },
};

// ---------------------------------------------------------------------------
// 8. NEW JOB PAGE
// ---------------------------------------------------------------------------
const NewJobPage = {
  queue: [],  // [{file, filename, size, status, pct, jobId, error}, ...]
  init() {
    // Dropzone
    const dz = $('#dropzone');
    const input = $('#file-input');
    dz.addEventListener('click', () => input.click());
    dz.addEventListener('dragover', (e) => { e.preventDefault(); dz.classList.add('dragover'); });
    dz.addEventListener('dragleave', () => dz.classList.remove('dragover'));
    dz.addEventListener('drop', (e) => {
      e.preventDefault(); dz.classList.remove('dragover');
      // Multi-file support: add ALL dropped files
      const files = Array.from(e.dataTransfer.files || []);
      for (const f of files) NewJobPage.handleFile(f);
    });
    input.addEventListener('change', (e) => {
      const files = Array.from(e.target.files || []);
      for (const f of files) NewJobPage.handleFile(f);
      // Reset so same file can be re-added
      e.target.value = '';
    });
    // Settings overrides
    ['opt-model', 'opt-language', 'opt-position', 'opt-words', 'opt-font-color', 'opt-spellfix'].forEach((id) => {
      $(`#${id}`).addEventListener('change', () => {
        NewJobPage.refreshSubmit();
        NewJobPage.checkPreflight();
        NewJobPage.saveDraft();
      });
      // Also listen to 'input' for immediate text changes
      $(`#${id}`).addEventListener('input', () => NewJobPage.saveDraft());
    });
    // Submit
    $('#btn-submit-job').addEventListener('click', NewJobPage.submit);
    // Draft: restore on init, wire "Clear draft" button
    NewJobPage.restoreDraft();
    NewJobPage.wireDraftClear();
    NewJobPage.wireTrySample();
    NewJobPage.updateDraftIndicator();
    // Subscribe to draft save events to update the indicator
    Drafts.onChange('newjob', () => NewJobPage.updateDraftIndicator());
  },

  // Collect current form state (not file content, just settings)
  collectDraftState() {
    const state = {
      model_name: $('#opt-model')?.value || null,
      language: $('#opt-language')?.value || null,
      position: $('#opt-position')?.value || null,
      max_words_per_line: $('#opt-words')?.value || null,
      font_color: $('#opt-font-color')?.value || null,
      ai_spellfix_before_burn: $('#opt-spellfix')?.checked || false,
      template_id: Store.selectedTemplate || null,
    };
    return state;
  },

  // Apply a draft state to the form
  applyDraftState(state) {
    if (!state) return;
    if (state.model_name) $('#opt-model').value = state.model_name;
    if (state.language) $('#opt-language').value = state.language;
    if (state.position) $('#opt-position').value = state.position;
    if (state.max_words_per_line) $('#opt-words').value = state.max_words_per_line;
    if (state.font_color) $('#opt-font-color').value = state.font_color;
    if (typeof state.ai_spellfix_before_burn === 'boolean') $('#opt-spellfix').checked = state.ai_spellfix_before_burn;
    if (state.template_id) Store.selectedTemplate = state.template_id;
  },

  saveDraft() {
    Drafts.debouncedSave('newjob', () => NewJobPage.collectDraftState(), 500);
  },

  restoreDraft() {
    const draft = Drafts.load('newjob');
    if (!draft) return;
    // Only restore if form is empty (don't overwrite user input)
    const current = NewJobPage.collectDraftState();
    const isEmpty = !current.model_name && !current.language && !current.position;
    if (!isEmpty) {
      console.log('Form not empty, skipping draft restore');
      return;
    }
    NewJobPage.applyDraftState(draft.state);
    const age = Drafts.formatAge(draft.ageMs);
    toast(`📝 กู้คืน draft (${age})`, 'info', 3000);
    NewJobPage.refreshSubmit();
  },

  wireDraftClear() {
    const btn = $('#newjob-clear-draft');
    if (!btn || btn.dataset.wired) return;
    btn.addEventListener('click', () => {
      if (!Drafts.has('newjob')) {
        toast('ไม่มี draft', 'info');
        return;
      }
      Drafts.clear('newjob');
      toast('🗑 ล้าง draft แล้ว', 'success');
    });
    btn.dataset.wired = '1';
  },

  wireTrySample() {
    const btn = $('#newjob-try-sample');
    if (!btn || btn.dataset.wired) return;
    btn.addEventListener('click', () => {
      // Apply sample settings (HARD RULE: "▶ Try sample" button for empty form)
      $('#opt-model').value = 'pathumma';
      $('#opt-language').value = 'th';
      $('#opt-position').value = 'bottom';
      $('#opt-words').value = '4';
      $('#opt-font-color').value = '#FFFF00';
      $('#opt-spellfix').checked = true;
      Store.selectedTemplate = 'default';
      NewJobPage.saveDraft();
      NewJobPage.refreshSubmit();
      NewJobPage.checkPreflight();
      toast('▶ ใส่ค่าตัวอย่างแล้ว (AI / ไทย / ล่าง)', 'success', 2500);
    });
    btn.dataset.wired = '1';
  },

  updateDraftIndicator() {
    const ind = $('#newjob-draft-indicator');
    if (!ind) return;
    const draft = Drafts.load('newjob');
    if (draft) {
      const age = Drafts.formatAge(draft.ageMs);
      // A8: If cloned from another job, show that
      if (draft.state._cloned_from) {
        ind.textContent = `📋 cloned from "${draft.state._cloned_from}" · ${age}`;
        ind.classList.remove('hidden');
      } else {
        ind.textContent = `💾 draft: ${age}`;
        ind.classList.remove('hidden');
      }
    } else {
      ind.classList.add('hidden');
    }
  },
  handleFile(file) {
    if (file.size > 500 * 1024 * 1024) {
      toast(`"${file.name}" is too large (max 500 MB)`, 'error');
      return;
    }
    // Avoid duplicates
    if (NewJobPage.queue.some((q) => q.filename === file.name && q.size === file.size)) {
      toast(`"${file.name}" already in queue`, 'info');
      return;
    }
    const item = {
      file, filename: file.name, size: file.size,
      status: 'pending', pct: 0, jobId: null, error: null,
    };
    NewJobPage.queue.push(item);
    NewJobPage.renderQueue();
    NewJobPage.refreshSubmit();
    NewJobPage.checkPreflight();
    NewJobPage.checkAiSuggest();
    // Auto-start upload of just-added item if it's the first (UX: drop → uploads)
    if (NewJobPage.queue.length === 1 && item.status === 'pending') {
      NewJobPage.startUpload(0);
    }
  },
  removeFromQueue(idx) {
    const item = NewJobPage.queue[idx];
    if (item && item.status === 'uploading') {
      toast('Cannot remove a file that is uploading', 'error');
      return;
    }
    NewJobPage.queue.splice(idx, 1);
    NewJobPage.renderQueue();
    NewJobPage.refreshSubmit();
  },
  renderQueue() {
    const list = $('#upload-queue');
    if (!list) return;
    if (NewJobPage.queue.length === 0) {
      list.innerHTML = '';
      this.renderBatchSummary();
      return;
    }

    // Compact grid view for 5+ files
    const useGrid = NewJobPage.queue.length >= 5;
    const containerCls = useGrid ? 'upload-queue-grid' : 'upload-queue-list';

    list.className = containerCls;
    list.innerHTML = NewJobPage.queue.map((q, i) => {
      const statusBadge = q.status === 'pending' ? '<span class="badge badge-pending">⏳</span>'
        : q.status === 'uploading' ? '<span class="badge badge-running">⬆️</span>'
        : q.status === 'processing' ? '<span class="badge badge-running">⚙️</span>'
        : q.status === 'done' ? '<span class="badge badge-done">✓</span>'
        : q.status === 'error' ? '<span class="badge badge-error">✗</span>'
        : '<span class="badge">?</span>';

      if (useGrid) {
        // Compact card for grid view
        return `
          <div class="upload-queue-card ${q.status}" data-i="${i}" title="${escapeHtml(q.filename)}">
            <div class="upload-queue-card-top">
              <span class="upload-queue-card-name">${escapeHtml(q.filename)}</span>
              <button class="upload-queue-remove" data-i="${i}" title="Remove">×</button>
            </div>
            <div class="upload-queue-bar"><div style="width:${q.pct}%;"></div></div>
            <div class="upload-queue-card-status">
              ${statusBadge} ${q.pct}%
            </div>
          </div>
        `;
      }
      // List view for < 5 files
      return `
        <div class="upload-queue-row" data-i="${i}">
          <div class="upload-queue-name" title="${escapeHtml(q.filename)}">${escapeHtml(q.filename)} · ${fmt.bytes(q.size)}</div>
          <div class="upload-queue-bar"><div style="width:${q.pct}%;"></div></div>
          <div class="upload-queue-pct">${statusBadge} ${q.pct}%</div>
          <button class="upload-queue-remove" data-i="${i}" title="Remove">×</button>
        </div>
      `;
    }).join('');
    list.querySelectorAll('.upload-queue-remove').forEach((b) => {
      b.addEventListener('click', (e) => {
        e.stopPropagation();
        NewJobPage.removeFromQueue(parseInt(b.dataset.i));
      });
    });
    // Add "Download all" button when applicable
    this.renderBatchSummary();
  },

  renderBatchSummary() {
    // Render batch summary header (always visible above queue)
    let summary = $('#batch-summary');
    const q = NewJobPage.queue;
    if (q.length === 0) {
      if (summary) summary.remove();
      return;
    }
    const done = q.filter(x => x.status === 'done' && x.job_id).length;
    const error = q.filter(x => x.status === 'error').length;
    const running = q.filter(x => x.status === 'uploading' || x.status === 'processing').length;
    const pending = q.filter(x => x.status === 'pending').length;
    const total = q.length;
    const totalSize = q.reduce((s, x) => s + (x.size || 0), 0);
    const overallPct = total ? Math.round((done / total) * 100) : 0;

    if (!summary) {
      summary = document.createElement('div');
      summary.id = 'batch-summary';
      const queue = $('#upload-queue');
      if (queue && queue.parentNode) queue.parentNode.insertBefore(summary, queue);
    }

    const downloadEnabled = done > 0;
    const allDone = done + error === total && done > 0;

    summary.innerHTML = `
      <div class="batch-summary-header">
        <div class="batch-summary-stats">
          <strong>📦 ${t('batch.title') || 'Batch'}:</strong>
          <span class="batch-stat done">✓ ${done}</span>
          ${running ? `<span class="batch-stat running">⚙️ ${running}</span>` : ''}
          ${pending ? `<span class="batch-stat pending">⏳ ${pending}</span>` : ''}
          ${error ? `<span class="batch-stat error">✗ ${error}</span>` : ''}
          <span class="batch-stat total">(${total} ${t('batch.total') || 'files'}, ${fmt.bytes(totalSize)})</span>
        </div>
        <div class="batch-summary-actions">
          ${downloadEnabled ? `<button class="btn btn-primary" id="btn-bulk-download">
            ⬇️ ${t('batch.download_all') || 'Download all'} (${done} ${fmt.bytes(0).replace('0 B', 'files')})
          </button>` : ''}
        </div>
      </div>
      <div class="batch-summary-bar"><div style="width:${overallPct}%;"></div></div>
      ${allDone ? `<div class="batch-summary-complete">🎉 ${t('batch.complete') || 'All done!'} <a href="/history">${t('batch.view_history') || 'View in history'}</a></div>` : ''}
    `;

    const dlBtn = $('#btn-bulk-download');
    if (dlBtn) {
      dlBtn.addEventListener('click', () => NewJobPage.bulkDownload());
    }
  },

  async bulkDownload() {
    // Get all job_ids that are done
    const doneJobs = NewJobPage.queue.filter(x => x.status === 'done' && x.job_id);
    if (doneJobs.length === 0) {
      toast(t('batch.no_done') || 'No completed jobs to download', 'warn');
      return;
    }
    let url;
    // Prefer batch download if we have a batch_id
    if (NewJobPage._batchId) {
      url = `/api/batches/${NewJobPage._batchId}/download`;
    } else {
      if (doneJobs.length > 50) {
        toast(t('batch.too_many') || 'Max 50 jobs per download. Please download in batches.', 'warn');
      }
      const ids = doneJobs.slice(0, 50).map(x => x.job_id).join(',');
      url = `/api/jobs/download/bulk?ids=${ids}`;
    }
    // Trigger download
    const a = document.createElement('a');
    a.href = url;
    a.target = '_blank';
    a.rel = 'noopener';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    toast(`${doneJobs.length} ${t('batch.downloading') || 'files downloading...'}`, 'info');
  },
  async startUpload(idx) {
    const item = NewJobPage.queue[idx];
    if (!item || item.status === 'uploading' || item.status === 'done') return;
    item.status = 'uploading';
    item.pct = 0;
    NewJobPage.renderQueue();
    try {
      // If this is a batch (3+ files), create batch first (only once)
      if (!NewJobPage._batchId && NewJobPage.queue.length >= 3) {
        try {
          const settings = NewJobPage.collectSettings();
          const batch = await api('POST', '/api/batches', {
            name: `batch-${new Date().toISOString().slice(0, 16).replace('T', '-')}`,
            settings,
          });
          NewJobPage._batchId = batch.batch_id;
          item.batchId = batch.batch_id;
          console.log('Created batch:', batch.batch_id);
        } catch (e) {
          console.warn('Failed to create batch (non-fatal):', e);
        }
      }

      // init
      const init = await api('POST', '/api/uploads/init', {
        filename: item.filename,
        size: item.size,
      });
      item.upload_id = init.upload_id;
      item.chunk_size = init.chunk_size;
      // chunked upload
      const file = item.file;
      const total = Math.ceil(file.size / item.chunk_size);
      let sent = 0;
      for (let i = 0; i < total; i++) {
        const start = i * item.chunk_size;
        const end = Math.min(start + item.chunk_size, file.size);
        const blob = file.slice(start, end);
        const buf = await blob.arrayBuffer();
        const resp = await fetch(`${API}/api/uploads/${item.upload_id}/chunk?index=${i}`, {
          method: 'POST',
          headers: {
            'Authorization': `Bearer ${Store.accessToken}`,
            'Content-Type': 'application/octet-stream',
          },
          body: buf,
        });
        if (!resp.ok) throw new Error(`Chunk ${i} failed: ${resp.status}`);
        sent += (end - start);
        item.pct = Math.round((sent / file.size) * 100);
        NewJobPage.renderQueue();
      }
      // complete
      const settings = NewJobPage.collectSettings();
      const complete = await api('POST', `/api/uploads/${item.upload_id}/complete`, {
        filename: item.filename,
        settings,
        batch_id: NewJobPage._batchId || '',
      });
      item.jobId = complete.job_id;
      item.status = 'done';
      NewJobPage.renderQueue();
      // Update rate-limit from response (server-authoritative)
      if (complete.rate_limit) {
        Store.rateLimit = {
          tier: complete.rate_limit.tier,
          limit: complete.rate_limit.limit,
          used: complete.rate_limit.used,
          remaining: complete.rate_limit.remaining,
          allowed: complete.rate_limit.remaining > 0,
          resets_at: complete.rate_limit.resets_at,
        };
        UIRateLimit.render();
      }
      // Navigate to first job detail
      if (idx === 0 || !NewJobPage._navigated) {
        NewJobPage._navigated = true;
        location.hash = `#/jobs/${complete.job_id}`;
      }
    } catch (err) {
      console.error('Upload failed:', err);
      item.status = 'error';
      item.error = err.message;
      NewJobPage.renderQueue();
      // Re-render rate limit (e.g. 429 already updated Store + showed modal)
      UIRateLimit.render();
      toast(`Upload failed: ${err.message}`, 'error');
    }
  },
  collectSettings() {
    const mode = $('#opt-mode') ? $('#opt-mode').value : 'normal';
    return {
      mode: mode,
      subtitle_template_id: (mode === 'easy' || mode === 'karaoke') ? 'karaoke_highlight' : Store.selectedTemplate,
      model_name: $('#opt-model').value,
      language: $('#opt-language').value,
      position: mode === 'karaoke' ? 'top' : $('#opt-position').value,
      max_words_per_line: (mode === 'easy' || mode === 'karaoke') ? 1 : (parseInt($('#opt-words').value, 10) || 4),
      font_size: mode === 'karaoke' ? 180 : undefined,
      karaoke_head_anchored: mode === 'karaoke' ? true : false,
      font_color: $('#opt-font-color').value,
      ai_spellfix_before_burn: $('#opt-spellfix').checked,
    };
  },
  refreshSubmit() {
    const ok = NewJobPage.queue.length > 0 && NewJobPage.queue.some((q) => q.status === 'done');
    $('#btn-submit-job').disabled = !ok;
    // Trigger preflight check
    if (ok) NewJobPage.checkPreflight();
  },
  preflight: { last: null, hasError: false },
  aiSuggest: { last: null, loading: false, lastKey: '' },
  async checkAiSuggest() {
    // Use the first pending file
    const target = NewJobPage.queue.find((q) => q.status === 'pending' || q.status === 'done');
    if (!target || !target.file) {
      $('#ai-suggest-panel').classList.add('hidden');
      return;
    }
    const key = `${target.file.name}|${target.file.size}`;
    if (NewJobPage.aiSuggest.lastKey === key && NewJobPage.aiSuggest.last) {
      NewJobPage.renderAiSuggest(NewJobPage.aiSuggest.last);
      return;
    }
    const panel = $('#ai-suggest-panel');
    const grid = $('#ai-suggest-grid');
    const source = $('#ai-suggest-source');
    panel.classList.remove('hidden');
    grid.innerHTML = '<div class="ai-suggest-loading">⏳ Asking AI for suggestions…</div>';
    source.textContent = '';
    NewJobPage.aiSuggest.loading = true;
    try {
      const r = await api('POST', '/api/autosu/suggest-templates', {
        filename: target.file.name,
        file_size_bytes: target.file.size,
        duration_sec: 0,  // unknown until probe
        language: $('#opt-language')?.value || 'auto',
      });
      NewJobPage.aiSuggest.last = r;
      NewJobPage.aiSuggest.lastKey = key;
      NewJobPage.renderAiSuggest(r);
    } catch (err) {
      console.warn('AI suggest failed:', err);
      grid.innerHTML = '<div class="ai-suggest-error">❌ ' + escapeHtml(err.message) + '</div>';
    } finally {
      NewJobPage.aiSuggest.loading = false;
    }
  },
  renderAiSuggest(r) {
    const panel = $('#ai-suggest-panel');
    const grid = $('#ai-suggest-grid');
    const source = $('#ai-suggest-source');
    panel.classList.remove('hidden');
    source.textContent = r.source === 'ai' ? '✨ AI-powered' : '🧠 Smart fallback';
    grid.innerHTML = '';
    for (const s of r.suggestions || []) {
      const card = document.createElement('div');
      card.className = 'ai-suggest-card';
      card.dataset.id = s.template_id;
      card.innerHTML = `
        <div class="ai-suggest-sample sample-${escapeHtml(s.sample_class)}">Aa</div>
        <div class="ai-suggest-name">${escapeHtml(s.name)}</div>
        <div class="ai-suggest-reason">${escapeHtml(s.reason)}</div>
        <button class="btn btn-primary btn-sm ai-suggest-apply" data-id="${escapeHtml(s.template_id)}" type="button">Use this</button>
      `;
      grid.appendChild(card);
    }
    // Bind apply buttons
    grid.querySelectorAll('.ai-suggest-apply').forEach((btn) => {
      btn.addEventListener('click', (ev) => {
        ev.stopPropagation();
        const tid = btn.dataset.id;
        Store.selectedTemplate = tid;
        // Update picker UI
        $$('.template-card').forEach((c) => c.classList.toggle('selected', c.dataset.id === tid));
        // Highlight this card briefly
        grid.querySelectorAll('.ai-suggest-card').forEach((c) => c.classList.remove('applied'));
        card.classList.add('applied');
        toast(`✨ Applied: ${tid}`, 'success');
        NewJobPage.refreshSubmit();
      });
    });
  },
  async checkPreflight() {
    // Pick the first pending file in queue
    const target = NewJobPage.queue.find((q) => q.status === 'pending' || q.status === 'done');
    if (!target || !target.file) {
      $('#preflight-panel').classList.add('hidden');
      return;
    }
    const settings = NewJobPage.collectSettings();
    const payload = {
      model_name: settings.model_name,
      file_size_bytes: target.file.size,
      duration_sec: 0, // we don't know duration until probe — use 0 (will assume avg)
      ai_spellfix: settings.ai_spellfix_before_burn,
    };
    try {
      const r = await api('POST', '/api/preflight/warn', payload);
      NewJobPage.preflight.last = r;
      NewJobPage.renderPreflight(r, target.file.size);
    } catch (err) {
      console.warn('Preflight check failed:', err);
      $('#preflight-panel').classList.add('hidden');
    }
  },
  renderPreflight(r, fileSize) {
    const panel = $('#preflight-panel');
    const eta = $('#preflight-eta');
    const system = $('#preflight-system');
    const warns = $('#preflight-warnings');
    panel.classList.remove('hidden');
    // ETA
    const totalSec = r.estimates.total_sec;
    let etaText = '';
    if (totalSec >= 3600) etaText = `⏱ ~${Math.round(totalSec / 60)} min`;
    else if (totalSec >= 60) etaText = `⏱ ~${Math.round(totalSec / 60)} min ${totalSec % 60}s`;
    else etaText = `⏱ ~${totalSec}s`;
    eta.textContent = etaText;
    eta.className = 'preflight-eta';
    // System
    const vramFree = r.vram_free_mb || 0;
    const modelVram = r.model.vram_mb;
    const systemText = `GPU: ${vramFree}MB free / ${modelVram}MB needed for ${r.model.name}`;
    system.textContent = systemText;
    // Warnings
    warns.innerHTML = '';
    NewJobPage.preflight.hasError = false;
    if (!r.warnings.length) {
      const div = document.createElement('div');
      div.className = 'preflight-ok';
      div.innerHTML = '✅ All clear — job should run smoothly';
      warns.appendChild(div);
    } else {
      for (const w of r.warnings) {
        const div = document.createElement('div');
        div.className = `preflight-warn preflight-${w.level}`;
        const icon = w.level === 'error' ? '❌' : w.level === 'warn' ? '⚠️' : 'ℹ️';
        div.innerHTML = `<span class="pw-icon">${icon}</span><span class="pw-msg">${escapeHtml(w.message)}</span>`;
        warns.appendChild(div);
        if (w.level === 'error') NewJobPage.preflight.hasError = true;
      }
    }
    // Block submit if any error
    const submitBtn = $('#btn-submit-job');
    if (NewJobPage.preflight.hasError) {
      submitBtn.disabled = true;
      submitBtn.title = 'Resolve errors above before starting';
    } else {
      submitBtn.disabled = false;
      submitBtn.title = '';
    }
  },
  async submit() {
    // Upload all pending files in queue
    const pending = NewJobPage.queue.map((q, i) => ({ q, i })).filter(({ q }) => q.status === 'pending');
    if (pending.length === 0) {
      const done = NewJobPage.queue.filter((q) => q.status === 'done' && q.jobId);
      if (done.length === 1) {
        location.hash = `#/jobs/${done[0].jobId}`;
      } else if (done.length > 1) {
        toast(`${done.length} jobs queued. Visit /jobs to see all.`, 'success');
        location.hash = `#/jobs`;
      }
      return;
    }
    $('#btn-submit-job').disabled = true;
    NewJobPage._navigated = false;
    // Upload serially (server worker is single-threaded anyway)
    for (const { i } of pending) {
      await NewJobPage.startUpload(i);
    }
    const done = NewJobPage.queue.filter((q) => q.status === 'done' && q.jobId);
    // Clear draft on successful submit
    if (done.length > 0) {
      Drafts.clear('newjob');
      NewJobPage.updateDraftIndicator();
    }
    if (done.length === 1) {
      location.hash = `#/jobs/${done[0].jobId}`;
    } else if (done.length > 1) {
      toast(`${done.length} jobs queued. Visit /jobs to see all.`, 'success');
      location.hash = `#/jobs`;
    }
  },
  renderTemplates() {
    const grid = $('#template-picker');
    grid.innerHTML = '';
    // Tier B #2: Top templates get a "popular" badge (curated list)
    const POPULAR_IDS = new Set(['yellow_pop', 'box', 'outline', 'karaoke_highlight']);
    // Tier B #2: Categorize for "best for" tags
    const TAGS = {
      default: ['clean', 'safe'],
      outline: ['noisy', 'clear'],
      yellow_pop: ['tiktok', 'social', 'viral'],
      neon: ['gaming', 'streamer'],
      blue_glow: ['youtube', 'tutorial'],
      box: ['caption', 'professional'],
      sticker: ['social', 'fun'],
      green_pop: ['gaming', 'tutorial'],
      karaoke_highlight: ['music', 'sing', 'dynamic'],
      luxury_gold: ['premium', 'luxury'],
      comic_burst: ['hook', 'energetic'],
      red_alert: ['urgent', 'news', 'breaking'],
      purple_punch: ['creator', 'colorful'],
      cyan_ice: ['cool', 'minimal'],
      orange_sale: ['sale', 'promo', 'shop'],
      white_shadow: ['minimal', 'clean'],
      black_label: ['podcast', 'interview'],
      retro_pixel: ['gaming', 'retro'],
      soft_pastel: ['lifestyle', 'calm'],
      lime_pop: ['social', 'fresh'],
      random_mix: ['fun', 'variety'],
    };
    for (const t of Store.templates) {
      const card = document.createElement('div');
      card.className = `tpl-card u-hover-lift ${t.id === Store.selectedTemplate ? 'selected' : ''}`;
      card.dataset.id = t.id;
      const tags = TAGS[t.id] || [];
      const tagsHtml = tags.slice(0, 3).map(tag => `<span class="tpl-card-tag">${escapeHtml(tag)}</span>`).join('');
      const popularHtml = POPULAR_IDS.has(t.id) ? '<span class="tpl-card-badge">⭐ ยอดนิยม</span>' : '';
      card.innerHTML = `
        ${popularHtml}
        <div class="tpl-card-sample sample-${t.sample_class}">Aa</div>
        <div class="tpl-card-body">
          <div class="tpl-card-name">${escapeHtml(t.name)}</div>
          <div class="tpl-card-tags">${tagsHtml}</div>
        </div>
        <div class="tpl-card-actions">
          <button class="btn btn-ghost btn-tiny btn-preview-tpl" data-id="${escapeHtml(t.id)}" type="button" title="ดูตัวอย่าง 5 วินาที">▶ Preview</button>
        </div>
      `;
      card.title = t.description;
      card.addEventListener('click', (ev) => {
        if (ev.target.closest('.btn-preview-tpl')) return;
        Store.selectedTemplate = t.id;
        // Update selection state
        $$('.tpl-card', grid).forEach((c) => c.classList.toggle('selected', c.dataset.id === t.id));
        // Update side panel
        NewJobPage._updateTplDetail(t);
        NewJobPage.refreshSubmit();
      });
      // Preview button
      const previewBtn = card.querySelector('.btn-preview-tpl');
      if (previewBtn) {
        previewBtn.addEventListener('click', (ev) => {
          ev.stopPropagation();
          openTemplatePreview(t.id, t.name);
        });
      }
      grid.appendChild(card);
    }
    // Show the initially-selected template in the detail panel
    const initial = Store.templates.find(t => t.id === Store.selectedTemplate) || Store.templates[0];
    if (initial) NewJobPage._updateTplDetail(initial);
  },
  // Tier B #2: Update the side detail panel when a template card is selected
  _updateTplDetail(t) {
    const panel = $('#tpl-detail');
    if (!panel) return;
    panel.innerHTML = `
      <div class="tpl-detail-sample sample-${t.sample_class}">Aa กขค</div>
      <h3 class="tpl-detail-name">${escapeHtml(t.name)}</h3>
      <p class="tpl-detail-desc">${escapeHtml(t.description || '')}</p>
      <div class="tpl-detail-id"><code>${escapeHtml(t.id)}</code></div>
      <div class="tpl-detail-actions">
        <button class="btn btn-primary btn-sm" id="tpl-select-btn" data-id="${escapeHtml(t.id)}">
          ✓ ใช้ template นี้
        </button>
        <button class="btn btn-ghost btn-sm" id="tpl-preview-btn" data-id="${escapeHtml(t.id)}">
          ▶ ดู Preview
        </button>
      </div>
    `;
    // Wire the side panel buttons
    const selectBtn = $('#tpl-select-btn');
    if (selectBtn) {
      selectBtn.addEventListener('click', () => {
        Store.selectedTemplate = t.id;
        $$('.tpl-card', $('#template-picker')).forEach((c) =>
          c.classList.toggle('selected', c.dataset.id === t.id));
        NewJobPage.refreshSubmit();
        toast(`เลือก template "${t.name}" แล้ว`, 'success');
      });
    }
    const previewBtn = $('#tpl-preview-btn');
    if (previewBtn) {
      previewBtn.addEventListener('click', () => openTemplatePreview(t.id, t.name));
    }
  },
};

// ---------------------------------------------------------------------------
// 9. JOBS LIST PAGE
// ---------------------------------------------------------------------------
const JobsList = {
  // State for search + filter
  _allJobs: [],         // All jobs from API
  _searchTerm: '',      // Current search term
  _activeStatus: 'all', // Current status filter
  _filterWired: false,  // Have we wired up the search/filter inputs?

  async refresh() {
    const list = $('#jobs-list');
    // UI/UX Pro Max Pattern 7: skeleton shimmer instead of "Loading…"
    list.innerHTML = `
      <div class="skeleton-row"><div class="skeleton skeleton-avatar"></div><div class="skeleton-row-body"><div class="skeleton skeleton-line"></div><div class="skeleton skeleton-line medium"></div></div></div>
      <div class="skeleton-row"><div class="skeleton skeleton-avatar"></div><div class="skeleton-row-body"><div class="skeleton skeleton-line"></div><div class="skeleton skeleton-line medium"></div></div></div>
      <div class="skeleton-row"><div class="skeleton skeleton-avatar"></div><div class="skeleton-row-body"><div class="skeleton skeleton-line"></div><div class="skeleton skeleton-line medium"></div></div></div>
    `;
    // Wire search/filter inputs once
    if (!JobsList._filterWired) JobsList._wireFilter();
    try {
      const data = await api('GET', '/api/jobs?limit=100');
      JobsList._allJobs = data.jobs || [];
      if (!JobsList._allJobs.length) {
        // UI/UX Pro Max Pattern 5: empty state with friendly CTA
        list.innerHTML = `
          <div class="empty-state">
            <div class="empty-state-icon">🎬</div>
            <h3 class="empty-state-title">ยังไม่มีงาน — มาเริ่มงานแรกกันเลย!</h3>
            <p class="empty-state-msg">อัปโหลดวิดีโอ แล้วให้ AI ช่วยใส่ซับอัตโนมัติ พร้อมเลือกสไตล์ได้หลายแบบ</p>
            <div class="empty-state-actions">
              <a href="#/new" class="empty-state-cta-primary">📤 อัปโหลดวิดีโอ</a>
              <a href="#/new?sample=1" class="empty-state-cta-secondary">▶ ลองตัวอย่าง</a>
            </div>
          </div>
        `;
        JobsList._updateCounts([]);
        return;
      }
      JobsList._render();
    } catch (err) {
      list.innerHTML = `
        <div class="empty-state">
          <div class="empty-state-icon">⚠️</div>
          <h3 class="empty-state-title">โหลดงานไม่สำเร็จ</h3>
          <p class="empty-state-msg">${escapeHtml(err.message)}</p>
          <div class="empty-state-actions">
            <button class="empty-state-cta-primary" onclick="JobsList.refresh()">🔄 ลองอีกครั้ง</button>
          </div>
        </div>
      `;
    }
  },
  // Tier B #1: Apply search + status filter to cached jobs, then re-render
  _render() {
    const list = $('#jobs-list');
    const term = JobsList._searchTerm.trim().toLowerCase();
    const status = JobsList._activeStatus;
    const filtered = JobsList._allJobs.filter(j => {
      if (status !== 'all' && j.status !== status) return false;
      if (term) {
        const hay = `${j.input_filename || ''} ${j.id}`.toLowerCase();
        if (!hay.includes(term)) return false;
      }
      return true;
    });
    // Update counts on filter chips
    JobsList._updateCounts(JobsList._allJobs);
    // Update meta
    const meta = $('#jobs-list-meta');
    if (meta) {
      if (term || status !== 'all') {
        meta.classList.remove('hidden');
        $('#jobs-list-count').textContent = filtered.length;
      } else {
        meta.classList.add('hidden');
      }
    }
    if (!filtered.length) {
      // No-results state (different from "no jobs at all")
      const filterDesc = status !== 'all'
        ? `สถานะ "${status}"`
        : '';
      const searchDesc = term ? `ที่ตรงกับ "${escapeHtml(term)}"` : '';
      const joiner = (filterDesc && searchDesc) ? ' และ ' : '';
      list.innerHTML = `
        <div class="jobs-no-results">
          <div style="font-size: 2em; opacity: 0.5; margin-bottom: 0.6rem;">🔍</div>
          <div><strong>ไม่พบงาน${filterDesc}${joiner}${searchDesc}</strong></div>
          <div class="jobs-no-results-hint">ลองเปลี่ยน filter หรือคำค้นหา</div>
        </div>
      `;
      return;
    }
    list.innerHTML = '';
    for (const j of filtered) {
      list.appendChild(JobsList.rowEl(j));
    }
  },
  // Update the count badges on each filter chip
  _updateCounts(all) {
    const counts = {
      all: all.length,
      running: 0, pending: 0, done: 0, error: 0,
    };
    for (const j of all) {
      if (counts[j.status] !== undefined) counts[j.status]++;
    }
    for (const k of Object.keys(counts)) {
      const el = $(`#jobs-count-${k}`);
      if (el) el.textContent = counts[k];
    }
  },
  // Wire search input + filter chip clicks (one-time)
  _wireFilter() {
    JobsList._filterWired = true;
    // Search input — debounce 200ms
    const searchInput = $('#jobs-search');
    if (searchInput) {
      let timer;
      searchInput.addEventListener('input', (e) => {
        clearTimeout(timer);
        const val = e.target.value;
        JobsList._searchTerm = val;
        const clearBtn = $('#jobs-search-clear');
        if (clearBtn) clearBtn.classList.toggle('hidden', !val);
        timer = setTimeout(() => JobsList._render(), 200);
      });
    }
    // Search clear button
    const clearBtn = $('#jobs-search-clear');
    if (clearBtn) {
      clearBtn.addEventListener('click', () => {
        if (searchInput) searchInput.value = '';
        JobsList._searchTerm = '';
        clearBtn.classList.add('hidden');
        JobsList._render();
        if (searchInput) searchInput.focus();
      });
    }
    // Filter chip clicks
    document.querySelectorAll('.filter-chip').forEach(chip => {
      chip.addEventListener('click', () => {
        const status = chip.getAttribute('data-status');
        JobsList._activeStatus = status;
        // Update active state
        document.querySelectorAll('.filter-chip').forEach(c => {
          c.classList.toggle('active', c === chip);
          c.setAttribute('aria-selected', c === chip ? 'true' : 'false');
        });
        JobsList._render();
      });
    });
    // Clear filters button
    const clearFilters = $('#jobs-list-clear-filters');
    if (clearFilters) {
      clearFilters.addEventListener('click', () => {
        JobsList._searchTerm = '';
        JobsList._activeStatus = 'all';
        if (searchInput) searchInput.value = '';
        if (clearBtn) clearBtn.classList.add('hidden');
        // Reset active chip
        document.querySelectorAll('.filter-chip').forEach(c => {
          c.classList.toggle('active', c.getAttribute('data-status') === 'all');
          c.setAttribute('aria-selected', c.getAttribute('data-status') === 'all' ? 'true' : 'false');
        });
        JobsList._render();
      });
    }
  },
  rowEl(j) {
    const row = document.createElement('div');
    row.className = 'job-row u-hover-lift';
    row.innerHTML = `
      <div class="job-row-info">
        <div class="job-row-filename">${escapeHtml(j.input_filename || j.id)}</div>
        <div class="job-row-meta">
          ${escapeHtml(j.id.slice(0, 8))} · ${fmt.bytes(j.input_size)} · ${fmt.date(j.created_at)}
          ${j.progress_pct > 0 && j.status === 'running' ? ` · ${j.progress_pct}%` : ''}
        </div>
      </div>
      <div class="job-row-status">
        <span class="badge badge-${j.status}">${j.status}</span>
        ${j.status === 'done' ? '<span class="badge">' + j.total_outputs + ' file' + (j.total_outputs !== 1 ? 's' : '') + '</span>' : ''}
      </div>
    `;
    row.addEventListener('click', () => { location.hash = `#/jobs/${j.id}`; });
    return row;
  },
};

// ---------------------------------------------------------------------------
// 10. JOB DETAIL PAGE
// ---------------------------------------------------------------------------
const JobDetail = {
  currentJobId: null,
  eventSource: null,
  ws: null,
  wsRetryCount: 0,
  async open(jobId) {
    JobDetail.currentJobId = jobId;
    $('#jd-id').textContent = jobId.slice(0, 12);
    JobDetail.refresh();
    JobDetail.wireRetryPhase();
    // Close any existing connection
    if (JobDetail.eventSource) JobDetail.eventSource.close();
    if (JobDetail.ws) { try { JobDetail.ws.close(); } catch {} JobDetail.ws = null; }
    // Try WebSocket first (faster, lower overhead)
    const wsUrl = `${WS_URL}/ws/jobs/${jobId}?token=${encodeURIComponent(Store.accessToken || '')}`;
    try {
      JobDetail.ws = new WebSocket(wsUrl);
      JobDetail.ws.onopen = () => {
        JobDetail.wsRetryCount = 0;
        JobDetail.markConnection('live');
      };
      JobDetail.ws.onmessage = (e) => {
        try { JobDetail.handleWsMessage(JSON.parse(e.data)); } catch {}
      };
      JobDetail.ws.onerror = () => {
        // WS failed — fall back to SSE
        JobDetail.markConnection('polling');
      };
      JobDetail.ws.onclose = (ev) => {
        JobDetail.markConnection('idle');
        // If the job is still running, retry WS (or fall back to SSE)
        const jid = JobDetail.currentJobId;
        if (!jid) return;
        if (JobDetail._statusLive && JobDetail.wsRetryCount < 3 && ev && ev.code !== 1000) {
          JobDetail.wsRetryCount += 1;
          setTimeout(() => JobDetail.open(jid), 1500);
        } else {
          JobDetail.startSse(jid);
        }
      };
    } catch (err) {
      JobDetail.startSse(jobId);
    }
  },
  handleWsMessage(d) {
    if (!d || !d.type) return;
    if (d.type === 'snapshot') {
      // Initial state from server
      JobDetail.applyStatus(d.job);
    } else if (d.type === 'progress') {
      $('#jd-bar').style.width = `${d.pct}%`;
      $('#jd-msg').textContent = d.msg;
      if (d.status) {
        $('#jd-status').className = `badge badge-${d.status}`;
        $('#jd-status').textContent = d.status;
        JobDetail._statusLive = ['done', 'error', 'cancelled'].includes(d.status) ? false : true;
      }
      // UI/UX Pro Max Pattern 2: Update phase chips on every progress event
      JobDetail.updatePhaseChips({
        status: d.status || 'running',
        progress_pct: d.pct,
        progress_msg: d.msg,
      });
    } else if (d.type === 'event') {
      JobDetail.appendEvent(d);
    } else if (d.type === 'done') {
      JobDetail.markConnection('idle');
      toast('Job complete!', 'success');
      // A2: Trigger browser notification
      if (typeof Notif !== 'undefined') {
        Notif.notifyJobComplete({
          id: JobDetail.currentJobId,
          input_filename: $('#jd-filename')?.textContent || 'video',
          total_outputs: 1,
        });
      }
      JobDetail.refresh();
    } else if (d.type === 'error') {
      JobDetail.markConnection('idle');
      toast(`Job failed: ${d.message || ''}`, 'error');
      // A2: Notify on error too
      if (typeof Notif !== 'undefined') {
        Notif.show('❌ Job ล้มเหลว', {
          body: d.message || 'มีปัญหาในการประมวลผล',
          tag: `job-error-${JobDetail.currentJobId}`,
          data: { url: `/#/jobs/${JobDetail.currentJobId}` },
        });
      }
      JobDetail.refresh();
    } else if (d.type === 'cancelled') {
      JobDetail.markConnection('idle');
      toast('Job cancelled', 'info');
      JobDetail.refresh();
    } else if (d.type === 'ping') {
      // keep-alive — no-op
    }
  },
  applyStatus(j) {
    if (!j) return;
    $('#jd-filename').textContent = j.input_filename;
    $('#jd-size').textContent = fmt.bytes(j.input_size);
    $('#jd-created').textContent = fmt.date(j.created_at);
    $('#jd-started').textContent = fmt.date(j.started_at);
    $('#jd-finished').textContent = fmt.date(j.finished_at);
    $('#jd-status').className = `badge badge-${j.status}`;
    $('#jd-status').textContent = j.status;
    $('#jd-bar').style.width = `${j.progress_pct || 0}%`;
    $('#jd-msg').textContent = j.progress_msg || (j.error ? `❌ ${j.error}` : '');
    JobDetail._statusLive = ['pending', 'running'].includes(j.status);
    // Update button visibility too (real-time)
    if (typeof j.output_paths !== 'undefined') {
      $('#jd-download').classList.toggle('hidden', j.status !== 'done' || !j.output_paths?.length);
    }
    $('#jd-cancel').classList.toggle('hidden', !['pending', 'running'].includes(j.status));
    $('#jd-retry').classList.toggle('hidden', j.status !== 'error');
    // A8: Clone button — always visible (works for any status)
    const cloneBtn = $('#jd-clone');
    if (cloneBtn) cloneBtn.classList.remove('hidden');
    // UI/UX Pro Max Pattern 2: Update phase chips based on status
    JobDetail.updatePhaseChips(j);
    // UI/UX Pro Max Pattern 9: Show video preview if job is done
    JobDetail.updateVideoPreview(j);
  },
  // UI/UX Pro Max Pattern 2: Map status → active phase
  updatePhaseChips(j) {
    const phaseMap = {
      pending:    { active: 'upload',    done: [] },
      running:    { active: null,        done: [] },
      done:       { active: null,        done: ['upload', 'transcribe', 'burn', 'package'] },
      error:      { active: null,        done: [] },
      cancelled:  { active: null,        done: [] },
    };
    // Map progress_msg keywords to phase
    let activePhase = phaseMap[j.status]?.active;
    let donePhases = phaseMap[j.status]?.done || [];
    if (j.status === 'running') {
      const msg = (j.progress_msg || '').toLowerCase();
      if (msg.includes('upload'))      activePhase = 'upload';
      else if (msg.includes('transcrib') || msg.includes('asr') || msg.includes('whisper') || msg.includes('pathumma')) activePhase = 'transcribe';
      else if (msg.includes('burn') || msg.includes('render') || msg.includes('subtitle')) activePhase = 'burn';
      else if (msg.includes('packag') || msg.includes('zip') || msg.includes('finaliz')) activePhase = 'package';
      else if (j.progress_pct < 25)   activePhase = 'upload';
      else if (j.progress_pct < 60)   activePhase = 'transcribe';
      else if (j.progress_pct < 90)   activePhase = 'burn';
      else                             activePhase = 'package';
    }
    // Apply to all phase chips
    document.querySelectorAll('#jd-phase-chips .phase-chip').forEach(chip => {
      const phase = chip.getAttribute('data-phase');
      chip.classList.remove('active', 'done', 'error', 'pending');
      const pctEl = chip.querySelector('.phase-chip-pct');
      if (donePhases.includes(phase)) {
        chip.classList.add('done');
        if (pctEl) pctEl.textContent = '100%';
      } else if (phase === activePhase) {
        chip.classList.add('active');
        if (pctEl) pctEl.textContent = `${j.progress_pct || 0}%`;
      } else if (j.status === 'error') {
        chip.classList.add('error');
      } else {
        chip.classList.add('pending');
        if (pctEl) pctEl.textContent = '';
      }
    });
  },
  // UI/UX Pro Max Pattern 9: Click-to-play video preview
  updateVideoPreview(j) {
    const container = $('#jd-video-preview');
    const player = $('#jd-video-player');
    const sizeEl = $('#jd-video-size');
    if (!container || !player) return;
    // Only show for done jobs with outputs
    if (j.status !== 'done' || !j.output_paths || !j.output_paths.length) {
      container.style.display = 'none';
      return;
    }
    // Find a video output (mp4)
    const videoOut = j.output_paths.find(p => /\.(mp4|mov|webm)$/i.test(p)) || j.output_paths[0];
    if (!videoOut) {
      container.style.display = 'none';
      return;
    }
    container.style.display = 'block';
    const videoUrl = `/api/jobs/${encodeURIComponent(j.id)}/download/${encodeURIComponent(videoOut.split('/').pop())}`;
    player.src = videoUrl;
    player.poster = `/api/jobs/${encodeURIComponent(j.id)}/thumbnail`;
    if (sizeEl) sizeEl.textContent = fmt.bytes(j.output_size || 0);
    // Wire poster click → play
    const poster = $('#jd-video-poster');
    if (poster && !poster._wired) {
      poster._wired = true;
      const start = () => {
        container.classList.add('playing');
        player.play().catch(() => {});
      };
      poster.addEventListener('click', start);
      poster.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); start(); }
      });
    }
    // Reset on ended
    player.addEventListener('ended', () => {
      container.classList.remove('playing');
    }, { once: true });
  },
  markConnection(state) {
    const el = $('#jd-conn');
    if (!el) return;
    el.classList.remove('conn-live', 'conn-polling', 'conn-idle');
    el.classList.add(`conn-${state}`);
    el.textContent = state === 'live' ? '🟢 Live' : state === 'polling' ? '🟡 Polling' : '⚫ Idle';
    el.title = state === 'live' ? 'WebSocket connected — updates push instantly'
      : state === 'polling' ? 'SSE polling active'
      : 'No live updates';
  },
  startSse(jobId) {
    // Close any existing connection
    if (JobDetail.eventSource) { JobDetail.eventSource.close(); JobDetail.eventSource = null; }
    if (JobDetail.ws) { try { JobDetail.ws.close(); } catch(e){} JobDetail.ws = null; }

    const token = encodeURIComponent(Store.accessToken || '');
    const wsUrl = (location.protocol === 'https:' ? 'wss://' : 'ws://') +
                  location.host + `/ws/jobs/${jobId}?token=${token}`;

    // Try WebSocket first (real-time, no polling)
    let useFallback = false;
    try {
      JobDetail.ws = new WebSocket(wsUrl);
      JobDetail.markConnection('live');

      JobDetail.ws.onopen = () => {
        JobDetail.markConnection('live');
        // Send ping every 25s to keep alive
        JobDetail._wsPingInterval = setInterval(() => {
          if (JobDetail.ws && JobDetail.ws.readyState === 1) {
            JobDetail.ws.send('ping');
          }
        }, 25000);
      };

      JobDetail.ws.onmessage = (e) => {
        try {
          const d = JSON.parse(e.data);
          if (d.type === 'progress') {
            $('#jd-bar').style.width = `${d.pct || 0}%`;
            $('#jd-msg').textContent = d.msg || '';
            const phase = d.phase ? ` [${d.phase}]` : '';
            if (d.phase) {
              // Update phase label
              const phaseEl = $('#jd-phase');
              if (phaseEl) phaseEl.textContent = phase;
            }
            // Don't change status badge on progress events (only on done/error)
          } else if (d.type === 'log') {
            JobDetail.appendEvent({ level: d.level || 'info', message: d.msg, ts: d.ts });
          } else if (d.type === 'done') {
            JobDetail.markConnection('idle');
            if (JobDetail._wsPingInterval) clearInterval(JobDetail._wsPingInterval);
            JobDetail.refresh();
            if (d.status === 'done') toast('✅ Job complete!', 'success');
            else if (d.status === 'error') toast(`❌ Job failed: ${d.error || 'unknown'}`, 'error');
            else if (d.status === 'cancelled') toast('⏹ Job cancelled', 'info');
          } else if (d.type === 'error') {
            JobDetail.markConnection('idle');
            toast(`❌ ${d.error || 'Job error'}`, 'error');
            JobDetail.refresh();
          } else if (d.type === 'ping' || d.type === 'pong') {
            // keepalive, ignore
          }
        } catch {}
      };

      JobDetail.ws.onerror = () => {
        // Fall back to SSE on error
        if (!useFallback) {
          useFallback = true;
          JobDetail.markConnection('polling');
          JobDetail._startSseFallback(jobId);
        }
      };

      JobDetail.ws.onclose = () => {
        if (JobDetail._wsPingInterval) clearInterval(JobDetail._wsPingInterval);
        // If user still on page, mark idle
        if (JobDetail.currentJobId === jobId) {
          JobDetail.markConnection('idle');
        }
      };
    } catch (e) {
      // WebSocket not supported, fall back
      useFallback = true;
      JobDetail.markConnection('polling');
      JobDetail._startSseFallback(jobId);
    }
  },

  _startSseFallback(jobId) {
    // Fallback to SSE for browsers without WebSocket
    JobDetail.eventSource = new EventSource(
      `${API}/api/jobs/${jobId}/events/stream?token=${encodeURIComponent(Store.accessToken || '')}`
    );
    JobDetail.markConnection('polling');
    JobDetail.eventSource.addEventListener('progress', (e) => {
      try {
        const d = JSON.parse(e.data);
        $('#jd-bar').style.width = `${d.pct}%`;
        $('#jd-msg').textContent = d.msg;
      } catch {}
    });
    JobDetail.eventSource.addEventListener('finished', (e) => {
      try {
        const d = JSON.parse(e.data);
        JobDetail.refresh();
        JobDetail.eventSource.close();
        if (d.status === 'done') toast('Job complete!', 'success');
        else if (d.status === 'error') toast(`Job failed: ${d.error}`, 'error');
      } catch {}
    });
  },

  async retryPhase(phase) {
    const id = JobDetail.currentJobId;
    if (!id) return;
    const phaseLabel = phase === 'all' ? '🔄 Full re-run' :
                       phase === 'transcribe' ? '🎙 Re-transcribe' :
                       '🔥 Re-burn';
    if (!confirm(`${phaseLabel}?

This will create a new job and queue it for processing.`)) return;
    try {
      const r = await api('POST', `/api/jobs/${id}/retry-phase`, { phase });
      toast(`${phaseLabel} queued: ${r.job_id.slice(0, 8)}`, 'success');
      // Navigate to the new job
      location.hash = `#/jobs/${r.job_id}`;
    } catch (e) {
      toast(`${phaseLabel} failed: ${e.message}`, 'error');
    }
  },
  async refresh() {
    const id = JobDetail.currentJobId;
    if (!id) return;
    try {
      const j = await api('GET', `/api/jobs/${id}`);
      $('#jd-filename').textContent = j.input_filename;
      $('#jd-size').textContent = fmt.bytes(j.input_size);
      $('#jd-created').textContent = fmt.date(j.created_at);
      $('#jd-started').textContent = fmt.date(j.started_at);
      $('#jd-finished').textContent = fmt.date(j.finished_at);
      $('#jd-status').className = `badge badge-${j.status}`;
      $('#jd-status').textContent = j.status;
      $('#jd-bar').style.width = `${j.progress_pct}%`;
      $('#jd-msg').textContent = j.progress_msg || (j.error ? `❌ ${j.error}` : '');
      // Actions
      $('#jd-download').classList.toggle('hidden', j.status !== 'done' || !j.output_paths?.length);
      $('#jd-cancel').classList.toggle('hidden', !['pending', 'running'].includes(j.status));
      $('#jd-retry').classList.toggle('hidden', j.status !== 'error');
      // A8: Clone button — always visible
      const cloneBtn = $('#jd-clone');
      if (cloneBtn) cloneBtn.classList.remove('hidden');
      $('#jd-delete').classList.toggle('hidden', false);
      // Per-phase retry buttons (show when error OR when done but user wants to re-burn with same template)
      const showRetryPhase = ['error', 'done', 'cancelled'].includes(j.status) && j.input_path;
      $('#jd-retry-phase-row').classList.toggle('hidden', !showRetryPhase);
      // Disable re-burn if no cues exist
      const hasCues = j.cues && j.cues.length > 0;
      const rbBtn = $('#jd-retry-burn');
      if (rbBtn) rbBtn.disabled = !hasCues;
      // Cues panel + re-burn (only for done subtitle jobs)
      const isDone = j.status === 'done' && (j.mode === 'autosu_only' || j.mode === 'autosu');
      await JobDetail.loadCues(isDone);
      await JobDetail.loadTemplates(isDone);
      // Compare before/after (only for done jobs with both input + output)
      JobDetail.loadCompare(j);
      // Events
      const ev = await api('GET', `/api/jobs/${id}/events?limit=300`);
      const box = $('#jd-events');
      box.innerHTML = '';
      for (const e of ev.events) JobDetail.appendEvent(e);
    } catch (err) {
      toast(`Failed to load job: ${err.message}`, 'error');
    }
  },
  async loadCues(show) {
    const panel = $('#jd-cues-panel');
    const list = $('#jd-cues-list');
    if (!show) {
      panel.style.display = 'none';
      return;
    }
    panel.style.display = '';
    try {
      const r = await api('GET', `/api/jobs/${JobDetail.currentJobId}/cues`);
      JobDetail.cues = r.cues || [];
      JobDetail.renderCues();
    } catch (e) {
      panel.style.display = 'none';
    }
  },
  cues: [],
  cuesDirty: false,
  renderCues() {
    const list = $('#jd-cues-list');
    if (!JobDetail.cues.length) {
      list.innerHTML = '<p class="form-hint" style="text-align:center; padding:1rem;">No cues (job hasn\'t transcribed yet).</p>';
      return;
    }
    list.innerHTML = JobDetail.cues.map((c, i) => `
      <div class="cue-row" data-i="${i}">
        <div class="cue-idx">#${c.index}</div>
        <div class="cue-time">${c.start.toFixed(2)}s → ${c.end.toFixed(2)}s</div>
        <div class="cue-text" data-i="${i}">${escapeHtml(c.text)}</div>
        <div class="cue-actions">
          <button class="btn btn-ghost" data-action="edit-cue" data-i="${i}">✏️</button>
        </div>
      </div>
    `).join('');
    list.querySelectorAll('[data-action="edit-cue"]').forEach((b) => {
      b.addEventListener('click', () => JobDetail.editCue(Number(b.dataset.i)));
    });
    list.querySelectorAll('.cue-text').forEach((t) => {
      t.addEventListener('dblclick', () => JobDetail.editCue(Number(t.dataset.i)));
    });
  },
  editCue(i) {
    const c = JobDetail.cues[i];
    if (!c) return;
    const cell = list.querySelector(`.cue-text[data-i="${i}"]`);
    if (!cell) return;
    cell.innerHTML = `<textarea data-i="${i}">${escapeHtml(c.text)}</textarea>`;
    const ta = cell.querySelector('textarea');
    ta.focus();
    ta.addEventListener('input', () => {
      JobDetail.cues[i].text = ta.value;
      JobDetail.cuesDirty = true;
      $('#jd-save-cues').classList.remove('hidden');
      $('#jd-cancel-edit').classList.remove('hidden');
    });
  },
  async loadTemplates(show) {
    const row = $('#jd-reburn-row');
    if (!show) { row.style.display = 'none'; return; }
    row.style.display = '';
    if ($('#jd-reburn-template').options.length) return;
    try {
      const r = await api('GET', '/api/autosu/templates');
      const sel = $('#jd-reburn-template');
      sel.innerHTML = (r.templates || []).map((t) =>
        `<option value="${escapeHtml(t.id)}">${escapeHtml(t.name)}</option>`
      ).join('');
    } catch (e) {
      // ignore — re-burn won't work without templates
    }
  },
  async reburn() {
    const tpl = $('#jd-reburn-template').value;
    if (!tpl) return;
    try {
      const r = await api('POST', `/api/jobs/${JobDetail.currentJobId}/reburn`, { subtitle_template_id: tpl });
      toast(`Re-burn queued: ${r.job_id.slice(0, 8)}`, 'success');
      location.hash = `#/jobs/${r.job_id}`;
    } catch (e) {
      toast('Re-burn failed: ' + e.message, 'error');
    }
  },

  wireRetryPhase() {
    // Wire the per-phase retry buttons (idempotent)
    if (JobDetail._retryPhaseWired) return;
    JobDetail._retryPhaseWired = true;
    const wire = (id, phase) => {
      const btn = $(id);
      if (!btn) return;
      btn.addEventListener('click', () => JobDetail.retryPhase(phase));
    };
    wire('#jd-retry-transcribe', 'transcribe');
    wire('#jd-retry-burn', 'burn');
    wire('#jd-retry-all', 'all');
    // Tier-2 #6: Navigate to the in-browser cue editor
    const editBtn = $('#jd-edit-cues');
    if (editBtn && !editBtn._wired) {
      editBtn._wired = true;
      editBtn.addEventListener('click', () => {
        const id = JobDetail.currentJobId;
        if (id) location.hash = `#/jobs/${id}/edit`;
      });
    }
    // A8: Clone job — copy settings to a new job draft
    const cloneBtn = $('#jd-clone');
    if (cloneBtn && !cloneBtn._wired) {
      cloneBtn._wired = true;
      cloneBtn.addEventListener('click', () => JobDetail.cloneJob());
    }
  },
  // A8: Clone this job's settings to the new-job draft
  async cloneJob() {
    try {
      // Fetch full job to get settings
      const data = await api('GET', `/api/jobs/${JobDetail.currentJobId}`);
      const settings = data.settings || {};
      // Build a draft for NewJobPage using the keys applyDraftState expects
      const draft = {
        template_id: settings.subtitle_template_id,
        model_name: settings.model_name,
        language: settings.language,
        position: settings.position,
        max_words_per_line: settings.max_words_per_line,
        font_color: settings.font_color,
        ai_spellfix_before_burn: settings.ai_spellfix_before_burn,
        // Meta — not used by applyDraftState but useful for display
        _cloned_from: data.input_filename,
        _cloned_job_id: data.id,
        _cloned_at: new Date().toISOString(),
      };
      // Save as newjob draft (Drafts API)
      Drafts.save('newjob', draft);
      toast(`📋 Cloned settings from "${data.input_filename}" — opening new job`, 'success', 2000);
      // Navigate to new job (draft will be auto-restored on load)
      setTimeout(() => { location.hash = '#/new'; }, 500);
    } catch (e) {
      toast('Clone failed: ' + e.message, 'error');
    }
  },
  async saveCues() {
    try {
      await api('PUT', `/api/jobs/${JobDetail.currentJobId}/cues`, { cues: JobDetail.cues });
      JobDetail.cuesDirty = false;
      $('#jd-save-cues').classList.add('hidden');
      $('#jd-cancel-edit').classList.add('hidden');
      toast('Cues saved', 'success');
    } catch (e) {
      toast('Save failed: ' + e.message, 'error');
    }
  },
  cancelEdit() {
    if (!JobDetail.cuesDirty || confirm('Discard unsaved changes?')) {
      JobDetail.cuesDirty = false;
      $('#jd-save-cues').classList.add('hidden');
      $('#jd-cancel-edit').classList.add('hidden');
      JobDetail.renderCues();
    }
  },
  async downloadSrt() {
    const a = document.createElement('a');
    a.href = `${API}/api/jobs/${JobDetail.currentJobId}/export.srt`;
    try {
      const r = await fetch(a.href, { headers: { Authorization: `Bearer ${Store.accessToken}` } });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const blob = await r.blob();
      triggerDownload(blob, `${JobDetail.currentJobId.slice(0, 8)}.srt`);
    } catch (e) { toast('SRT download failed: ' + e.message, 'error'); }
  },
  async downloadVtt() {
    const a = document.createElement('a');
    a.href = `${API}/api/jobs/${JobDetail.currentJobId}/export.vtt`;
    try {
      const r = await fetch(a.href, { headers: { Authorization: `Bearer ${Store.accessToken}` } });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const blob = await r.blob();
      triggerDownload(blob, `${JobDetail.currentJobId.slice(0, 8)}.vtt`);
    } catch (e) { toast('VTT download failed: ' + e.message, 'error'); }
  },
  compareLayout: 'side',
  comparePlaying: false,
  compareBinding: false,
  async loadCompare(j) {
    const panel = $('#jd-compare-panel');
    if (!panel) return;
    // Need: job is done + has input_path + has at least one .mp4 output
    const isSubtitleDone = j.status === 'done'
      && (j.mode === 'autosu_only' || j.mode === 'autosu')
      && Array.isArray(j.output_paths) && j.output_paths.length > 0
      && j.input_path;
    if (!isSubtitleDone) { panel.style.display = 'none'; return; }
    // Find the first .mp4 in output_paths
    const outMp4 = j.output_paths.find((p) => /\.mp4$/i.test(p));
    if (!outMp4) { panel.style.display = 'none'; return; }
    panel.style.display = '';
    // Set src on both videos — fetch a temp download URL
    const before = document.getElementById('jd-compare-before');
    const after = document.getElementById('jd-compare-after');
    if (!before || !after) return;
    const beforeUrl = `${API}/api/jobs/${j.id}/download/${encodeURIComponent((j.input_path.split('/').pop()))}`;
    const afterUrl = `${API}/api/jobs/${j.id}/download/${encodeURIComponent(outMp4.split('/').pop())}`;
    // Avoid reloading same video when user just clicks refresh
    if (before.src !== beforeUrl) { before.src = beforeUrl; before.load(); }
    if (after.src !== afterUrl) { after.src = afterUrl; after.load(); }
    // Layout switcher
    if (!JobDetail.compareBinding) {
      JobDetail.compareBinding = true;
      $$('.cmp-layout-btn').forEach((b) => {
        b.addEventListener('click', () => {
          $$('.cmp-layout-btn').forEach((x) => x.classList.remove('active'));
          b.classList.add('active');
          JobDetail.compareLayout = b.dataset.layout;
          const view = $('#jd-compare-view');
          view.classList.remove('cmp-side', 'cmp-stack', 'cmp-diff');
          view.classList.add(`cmp-${JobDetail.compareLayout}`);
        });
      });
      // Sync play/pause
      const playBtn = $('#jd-compare-play');
      if (playBtn) {
        playBtn.addEventListener('click', () => {
          if (before.paused || after.paused) {
            // Sync to earliest loaded position
            const t = Math.min(before.currentTime || 0, after.currentTime || 0);
            before.currentTime = t; after.currentTime = t;
            const p = before.play();
            const p2 = after.play();
            if (p && p.catch) p.catch(() => {});
            if (p2 && p2.catch) p2.catch(() => {});
            playBtn.textContent = '⏸ Pause Both';
            JobDetail.comparePlaying = true;
          } else {
            before.pause(); after.pause();
            playBtn.textContent = '▶ Play Both';
            JobDetail.comparePlaying = false;
          }
        });
      }
      // Auto-pause other when one ends
      before.addEventListener('play', () => { if (after.paused) after.play().catch(() => {}); });
      after.addEventListener('play', () => { if (before.paused) before.play().catch(() => {}); });
      before.addEventListener('pause', () => { if (!after.paused) after.pause(); });
      after.addEventListener('pause', () => { if (!before.paused) before.pause(); });
      // Keep times in sync when one scrubs
      let isSyncing = false;
      const syncTime = (src, dst) => {
        if (isSyncing) return;
        if (Math.abs(src.currentTime - dst.currentTime) > 0.15) {
          isSyncing = true;
          dst.currentTime = src.currentTime;
          setTimeout(() => { isSyncing = false; }, 50);
        }
      };
      before.addEventListener('seeked', () => syncTime(before, after));
      after.addEventListener('seeked', () => syncTime(after, before));
      before.addEventListener('timeupdate', () => syncTime(before, after));
      after.addEventListener('timeupdate', () => syncTime(after, before));
    }
  },
  appendEvent(e) {
    const box = $('#jd-events');
    const div = document.createElement('div');
    div.className = `job-event ${e.level || 'info'}`;
    const ts = e.ts ? new Date(e.ts).toLocaleTimeString() : '';
    div.innerHTML = `<span class="ts">${ts}</span>${escapeHtml(e.message)}`;
    box.appendChild(div);
    box.scrollTop = box.scrollHeight;
  },
  async cancel() {
    const id = JobDetail.currentJobId;
    if (!id) return;
    if (!confirm('Cancel this job? Any partial output will be deleted.')) return;
    try {
      await api('POST', `/api/jobs/${id}/cancel`);
      toast('Cancellation requested', 'info');
      // Close WS, refresh
      if (JobDetail.ws) { try { JobDetail.ws.close(); } catch {} JobDetail.ws = null; }
      JobDetail.markConnection('idle');
      setTimeout(() => JobDetail.refresh(), 500);
    } catch (e) {
      toast('Cancel failed: ' + e.message, 'error');
    }
  },
  async rerun() {
    const id = JobDetail.currentJobId;
    if (!id) return;
    if (!confirm('Re-run this job with the same settings?')) return;
    try {
      const r = await api('POST', `/api/jobs/${id}/rerun`);
      toast('Job re-queued', 'success');
      location.hash = `#/jobs/${r.id}`;
    } catch (e) {
      toast('Re-run failed: ' + e.message, 'error');
    }
  },
  async retryFailedPhase() {
    // Smart retry: for "error" jobs, re-run only the failed phase
    // (transcribe if no SRT, burn if SRT exists). Currently aliases to rerun.
    return JobDetail.rerun();
  },
  async download() {
    const id = JobDetail.currentJobId;
    if (!id) return;
    // Use direct window navigation — browser will save file via Content-Disposition
    const a = document.createElement('a');
    a.href = `${API}/api/jobs/${id}/download?_t=${Store.accessToken.slice(-8)}`;
    // Browsers don't add Authorization header for downloads via <a>, so we
    // need to fetch and save as Blob.
    try {
      const resp = await fetch(a.href, { headers: { Authorization: `Bearer ${Store.accessToken}` } });
      if (!resp.ok) throw new Error(`Download failed: ${resp.status}`);
      const blob = await resp.blob();
      const filename = parseFilename(resp) || `autosu-${id.slice(0, 8)}.mp4`;
      triggerDownload(blob, filename);
      toast('Download started', 'success');
    } catch (err) {
      toast(`Download failed: ${err.message}`, 'error');
    }
  },
  async cancel() {
    const id = JobDetail.currentJobId;
    try {
      await api('DELETE', `/api/jobs/${id}`);
      toast('Job cancelled', 'info');
      JobDetail.refresh();
    } catch (err) {
      toast(`Cancel failed: ${err.message}`, 'error');
    }
  },
  async deleteJob() {
    const id = JobDetail.currentJobId;
    if (!confirm('Delete this job and its outputs?')) return;
    try {
      await api('DELETE', `/api/jobs/${id}`);
      toast('Job deleted', 'success');
      location.hash = '#/jobs';
    } catch (err) {
      toast(`Delete failed: ${err.message}`, 'error');
    }
  },
};

function parseFilename(resp) {
  const cd = resp.headers.get('content-disposition') || '';
  const m = cd.match(/filename="?([^"]+)"?/);
  return m ? m[1] : null;
}

function triggerDownload(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// ---------------------------------------------------------------------------
// 11. SETTINGS PAGE
// ---------------------------------------------------------------------------
const SettingsPage = {
  async refresh() {
    if (!Store.user) return;
    try {
      const me = await api('GET', '/api/auth/me');
      $('#settings-email').textContent = me.email;
      $('#settings-display-name').value = me.display_name || '';
      $('#settings-role').textContent = me.role;
      $('#settings-plan').textContent = me.plan;
    } catch {}
    try {
      const data = await api('GET', '/api/autosu/settings');
      SettingsPage.renderAutosu(data.settings);
    } catch {}
    try {
      const rt = await api('GET', '/api/autosu/runtime');
      $('#runtime-ffmpeg').textContent = `${rt.ffmpeg_path} ${rt.ffmpeg_ok ? '✅' : '❌'}`;
      $('#runtime-cuda').textContent = rt.cuda_available ? '✅ Available' : '❌ Not available';
      $('#runtime-model').textContent = rt.model_loaded;
      $('#runtime-engine').textContent = `v${rt.engine_version}`;
    } catch {}
  },
  renderAutosu(s) {
    const wrap = $('#settings-autosu');
    wrap.innerHTML = `
      <div class="advanced-grid">
        <label><span>Default template</span>
          <select id="set-template">${Store.templates.map((t) =>
            `<option value="${t.id}" ${t.id === s.subtitle_template_id ? 'selected' : ''}>${escapeHtml(t.name)}</option>`
          ).join('')}</select>
        </label>
        <label><span>Default model</span>
          <select id="set-model">
            ${['tiny', 'base', 'small', 'medium', 'large'].map((m) =>
              `<option value="${m}" ${m === s.model_name ? 'selected' : ''}>${m}</option>`).join('')}
          </select>
        </label>
        <label><span>Default language</span>
          <input id="set-language" type="text" value="${escapeHtml(s.language)}" maxlength="10" />
        </label>
        <label><span>Default font size</span>
          <input id="set-font-size" type="number" min="20" max="500" value="${s.font_size}" />
        </label>
        <label><span>AI spellfix</span>
          <input id="set-spellfix" type="checkbox" ${s.ai_spellfix_before_burn ? 'checked' : ''} />
        </label>
        <label><span>Speech check</span>
          <input id="set-speech-check" type="checkbox" ${s.speech_check_before_burn ? 'checked' : ''} />
        </label>
      </div>
    `;
  },
  async saveProfile() {
    const displayName = $('#settings-display-name').value.trim();
    try {
      await api('PATCH', '/api/auth/me', { display_name: displayName });
      await Auth.refreshMe();
      toast('Profile saved', 'success');
    } catch (err) {
      toast(`Save failed: ${err.message}`, 'error');
    }
  },
  async saveAutosu() {
    const payload = {
      subtitle_template_id: $('#set-template').value,
      model_name: $('#set-model').value,
      language: $('#set-language').value.trim() || 'auto',
      font_size: parseInt($('#set-font-size').value, 10) || 220,
      ai_spellfix_before_burn: $('#set-spellfix').checked,
      speech_check_before_burn: $('#set-speech-check').checked,
    };
    try {
      await api('PUT', '/api/autosu/settings', payload);
      toast('AutoSu defaults saved', 'success');
    } catch (err) {
      toast(`Save failed: ${err.message}`, 'error');
    }
  },
};

// ---------------------------------------------------------------------------
// 12. TOAST
// ---------------------------------------------------------------------------
function toast(msg, type = 'info', duration = 3500) {
  const container = $('#toast-container');
  const div = document.createElement('div');
  div.className = `toast toast-${type}`;
  div.textContent = msg;
  container.appendChild(div);
  setTimeout(() => {
    div.style.opacity = '0';
    setTimeout(() => div.remove(), 200);
  }, duration);
}

// ---------------------------------------------------------------------------
// 13. ESCAPE HTML
// ---------------------------------------------------------------------------
function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

// ---------------------------------------------------------------------------
// 12.5. HISTORY PAGE (filter + search + bulk + re-run + export)
// ---------------------------------------------------------------------------
const HistoryPage = {
  filters: {
    dateRange: 'all',         // all | today | week | month | custom
    dateFrom: '',
    dateTo: '',
    statuses: new Set(['done', 'error', 'running', 'pending', 'cancelled']),
    modes: new Set(['autosu_only']),
    search: '',
    sortBy: 'created_at',
    sortDir: 'DESC',
  },
  page: 0,
  pageSize: 30,
  total: 0,
  selected: new Set(),

  refresh() {
    HistoryPage.load();
  },

  buildQuery() {
    const f = HistoryPage.filters;
    const parts = [];
    // Date range
    if (f.dateRange === 'today') {
      const d = new Date().toISOString().slice(0, 10);
      parts.push(`date_from=${d}`);
    } else if (f.dateRange === 'week') {
      const d = new Date(Date.now() - 7 * 86400e3).toISOString().slice(0, 10);
      parts.push(`date_from=${d}`);
    } else if (f.dateRange === 'month') {
      const d = new Date(Date.now() - 30 * 86400e3).toISOString().slice(0, 10);
      parts.push(`date_from=${d}`);
    } else if (f.dateRange === 'custom' && f.dateFrom) {
      parts.push(`date_from=${f.dateFrom}`);
      if (f.dateTo) parts.push(`date_to=${f.dateTo}`);
    }
    // Status (multi)
    if (f.statuses.size && f.statuses.size < 5) {
      parts.push(`status=${[...f.statuses].join(',')}`);
    }
    // Mode (multi)
    if (f.modes.size === 1) {
      parts.push(`mode=${[...f.modes][0]}`);
    }
    if (f.search) parts.push(`q=${encodeURIComponent(f.search)}`);
    parts.push(`sort_by=${f.sortBy}`);
    parts.push(`sort_dir=${f.sortDir}`);
    parts.push(`limit=${HistoryPage.pageSize}`);
    parts.push(`offset=${HistoryPage.page * HistoryPage.pageSize}`);
    return parts.join('&');
  },

  async load() {
    const table = $('#hist-table');
    if (!table) return;
    // UI/UX Pro Max Pattern 7: skeleton shimmer
    table.innerHTML = `
      <div class="skeleton-row"><div class="skeleton skeleton-avatar"></div><div class="skeleton-row-body"><div class="skeleton skeleton-line"></div><div class="skeleton skeleton-line medium"></div></div></div>
      <div class="skeleton-row"><div class="skeleton skeleton-avatar"></div><div class="skeleton-row-body"><div class="skeleton skeleton-line"></div><div class="skeleton skeleton-line medium"></div></div></div>
    `;
    HistoryPage.selected.clear();
    HistoryPage.updateSelectionUI();
    try {
      const r = await api('GET', `/api/jobs?${HistoryPage.buildQuery()}`);
      HistoryPage.total = r.total || 0;
      const jobs = r.jobs || [];
      HistoryPage.renderTable(jobs);
      $('#hist-count').textContent = `${HistoryPage.total} job${HistoryPage.total === 1 ? '' : 's'}`;
      const maxPage = Math.max(0, Math.ceil(HistoryPage.total / HistoryPage.pageSize) - 1);
      $('#hist-page-info').textContent = `page ${HistoryPage.page + 1} of ${maxPage + 1}`;
      $('#hist-prev').disabled = HistoryPage.page === 0;
      $('#hist-next').disabled = HistoryPage.page >= maxPage;
    } catch (e) {
      table.innerHTML = `<p class="form-hint" style="text-align:center; color:var(--danger);">Failed: ${escapeHtml(e.message)}</p>`;
    }
  },

  renderTable(jobs) {
    const table = $('#hist-table');
    if (!jobs.length) {
      table.innerHTML = '<div class="hist-row hist-empty">No jobs match these filters.</div>';
      return;
    }
    let html = `
      <div class="hist-row hist-head">
        <div></div>
        <div>When</div>
        <div>Status</div>
        <div>File</div>
        <div>Size</div>
        <div>Outputs</div>
        <div>Actions</div>
      </div>
    `;
    for (const j of jobs) {
      const when = (j.created_at || '').slice(0, 16).replace('T', ' ');
      const statusClass = {
        done: 'badge-ok', error: 'badge-err', running: 'badge-info',
        pending: 'badge-warn', cancelled: 'badge-faint',
      }[j.status] || 'badge-faint';
      const file = j.input_filename || j.id.slice(0, 8);
      html += `
        <div class="hist-row" data-id="${j.id}">
          <div><input type="checkbox" class="hist-check" data-id="${j.id}" ${HistoryPage.selected.has(j.id) ? 'checked' : ''} /></div>
          <div class="hist-when">${escapeHtml(when)}</div>
          <div><span class="badge ${statusClass} hist-badge">${escapeHtml(j.status)}</span></div>
          <div class="hist-file" title="${escapeHtml(file)}">${escapeHtml(file)}</div>
          <div class="hist-when">${fmt.bytes(j.input_size)}</div>
          <div class="hist-when">${j.total_outputs || 0} (${fmt.bytes(j.total_output_bytes)})</div>
          <div>
            <button class="btn btn-sm hist-rerun-btn" data-id="${j.id}">↻ Re-run</button>
            <button class="btn btn-ghost btn-sm hist-open-btn" data-id="${j.id}">Open</button>
          </div>
        </div>
      `;
    }
    table.innerHTML = html;
    // Wire row checkbox + buttons
    table.querySelectorAll('.hist-check').forEach((cb) => {
      cb.addEventListener('change', (e) => {
        const id = e.target.dataset.id;
        if (e.target.checked) HistoryPage.selected.add(id);
        else HistoryPage.selected.delete(id);
        HistoryPage.updateSelectionUI();
      });
      cb.addEventListener('click', (e) => e.stopPropagation());
    });
    table.querySelectorAll('.hist-rerun-btn').forEach((b) => {
      b.addEventListener('click', (e) => {
        e.stopPropagation();
        HistoryPage.rerun(b.dataset.id);
      });
    });
    table.querySelectorAll('.hist-open-btn').forEach((b) => {
      b.addEventListener('click', (e) => {
        e.stopPropagation();
        location.hash = `#/jobs/${b.dataset.id}`;
      });
    });
    table.querySelectorAll('.hist-row:not(.hist-head):not(.hist-empty)').forEach((r) => {
      r.addEventListener('click', () => { location.hash = `#/jobs/${r.dataset.id}`; });
    });
  },

  updateSelectionUI() {
    const n = HistoryPage.selected.size;
    $('#hist-rerun').disabled = n === 0;
    $('#hist-delete').disabled = n === 0;
    $('#hist-select-all').checked = false;
  },

  async rerun(id) {
    try {
      const r = await api('POST', `/api/jobs/${id}/rerun`);
      toast(`Re-queued: ${r.job.id.slice(0, 8)}`, 'success');
      HistoryPage.load();
    } catch (e) {
      toast('Re-run failed: ' + e.message, 'error');
    }
  },

  async bulkRerun() {
    const ids = [...HistoryPage.selected];
    if (!ids.length) return;
    if (!confirm(`Re-run ${ids.length} job(s)? (Creates new jobs, originals are kept)`)) return;
    let ok = 0, fail = 0;
    for (const id of ids) {
      try { await api('POST', `/api/jobs/${id}/rerun`); ok++; }
      catch { fail++; }
    }
    toast(`Re-run: ${ok} ok, ${fail} failed`, fail ? 'error' : 'success');
    HistoryPage.selected.clear();
    HistoryPage.load();
  },

  async bulkDelete() {
    const ids = [...HistoryPage.selected];
    if (!ids.length) return;
    if (!confirm(`Delete ${ids.length} job(s)? This removes files too. Cannot be undone.`)) return;
    try {
      const r = await api('POST', '/api/jobs/bulk-delete', { ids });
      toast(`Deleted ${r.deleted} (cancelled ${r.cancelled})`, 'success');
      HistoryPage.selected.clear();
      HistoryPage.load();
    } catch (e) {
      toast('Delete failed: ' + e.message, 'error');
    }
  },

  exportCsv() {
    const qs = HistoryPage.buildQuery().replace(/limit=\d+&offset=\d+/, 'limit=10000&offset=0');
    const url = `${API}/api/jobs/export.csv?${qs}`;
    const tok = Store.accessToken;
    // Use fetch + blob to send the Authorization header (browser downloads otherwise
    // hit CORS / cookie issues for cross-origin static HTML).
    fetch(url, { headers: { Authorization: `Bearer ${tok}` } })
      .then((r) => r.blob())
      .then((blob) => {
        const a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = `autosu-jobs-${new Date().toISOString().slice(0, 10)}.csv`;
        a.click();
        URL.revokeObjectURL(a.href);
      })
      .catch((e) => toast('Export failed: ' + e.message, 'error'));
  },

  applyFilters() {
    // Status checkboxes
    const statuses = new Set();
    $$('input[name="hist-status"]:checked').forEach((cb) => statuses.add(cb.value));
    HistoryPage.filters.statuses = statuses;
    // Mode checkboxes
    const modes = new Set();
    $$('input[name="hist-mode"]:checked').forEach((cb) => modes.add(cb.value));
    HistoryPage.filters.modes = modes;
    // Date range
    const dr = $$('input[name="hist-date"]:checked')[0]?.value || 'all';
    HistoryPage.filters.dateRange = dr;
    HistoryPage.filters.dateFrom = $('#hist-date-from')?.value || '';
    HistoryPage.filters.dateTo = $('#hist-date-to')?.value || '';
    // Search
    HistoryPage.filters.search = $('#hist-search')?.value.trim() || '';
    // Sort
    const [sb, sd] = ($('#hist-sort')?.value || 'created_at:DESC').split(':');
    HistoryPage.filters.sortBy = sb;
    HistoryPage.filters.sortDir = sd;
    HistoryPage.page = 0;
    HistoryPage.load();
  },

  resetFilters() {
    $$('input[name="hist-date"]')[0].checked = true;
    $$('input[name="hist-status"]').forEach((cb) => { cb.checked = true; });
    $$('input[name="hist-mode"]').forEach((cb) => { cb.checked = true; });
    $('#hist-search').value = '';
    $('#hist-sort').value = 'created_at:DESC';
    $('#hist-date-from').value = '';
    $('#hist-date-to').value = '';
    HistoryPage.applyFilters();
  },
};

// ---------------------------------------------------------------------------
// 12.3. GALLERY PAGE (public, no auth)
// ---------------------------------------------------------------------------
const GalleryPage = {
  page: 0,
  limit: 12,
  loading: false,
  async refresh() {
    const grid = $('#gallery-grid');
    if (!grid) return;
    if (GalleryPage.loading) return;
    GalleryPage.loading = true;
    try {
      const r = await api('GET', `/api/gallery/recent?limit=${GalleryPage.limit}&offset=${GalleryPage.page * GalleryPage.limit}`, null, { noAuth: true });
      if (GalleryPage.page === 0) grid.innerHTML = '';
      if (!r.jobs || r.jobs.length === 0) {
        if (GalleryPage.page === 0) {
          grid.innerHTML = `<p class="form-hint" style="text-align:center; padding:1rem; grid-column: 1 / -1;" data-i18n="gallery.empty">${escapeHtml(t('gallery.empty'))}</p>`;
        }
        return;
      }
      const html = r.jobs.map((j) => {
        const isVideo = (j.filename || '').match(/\.(mp4|mov|webm|mkv)$/i);
        const downloadUrl = `${API}/api/gallery/jobs/${j.id}/download/${encodeURIComponent(j.filename.split('.')[0] + '.autosu.mp4')}`;
        return `
          <div class="gallery-card">
            <div class="gallery-card-thumb" data-job-id="${j.id}">
              ${isVideo ? `<video src="${downloadUrl}" muted preload="metadata" playsinline></video>` : ''}
              <div class="play-overlay">▶</div>
            </div>
            <div class="gallery-card-info">
              <div class="gallery-card-title" title="${escapeHtml(j.filename)}">${escapeHtml(j.filename)}</div>
              <div class="gallery-card-meta">
                <span class="gallery-card-template">${escapeHtml(j.template_id)}</span>
                <span>${fmt.bytes(j.output_bytes)}</span>
              </div>
              <div class="gallery-card-meta">
                <span>${escapeHtml(t('gallery.by'))} ${escapeHtml(j.display_name)}</span>
                <span>${(j.finished_at || '').slice(0, 10)}</span>
              </div>
              <div class="gallery-actions">
                <button class="btn btn-ghost gallery-download" data-url="${downloadUrl}" data-filename="${escapeHtml(j.filename.split('.')[0] + '.autosu.mp4')}">${escapeHtml(t('gallery.download'))}</button>
              </div>
            </div>
          </div>
        `;
      }).join('');
      grid.insertAdjacentHTML('beforeend', html);
      // Wire up
      grid.querySelectorAll('.gallery-download').forEach((b) => {
        b.addEventListener('click', (e) => {
          e.stopPropagation();
          GalleryPage.downloadFile(b.dataset.url, b.dataset.filename);
        });
      });
      grid.querySelectorAll('.gallery-card').forEach((card) => {
        const v = card.querySelector('video');
        card.addEventListener('mouseenter', () => v && v.play().catch(() => {}));
        card.addEventListener('mouseleave', () => v && v.pause());
      });
    } catch (e) {
      console.warn('gallery load failed:', e);
    } finally {
      GalleryPage.loading = false;
    }
  },
  async downloadFile(url, filename) {
    try {
      const r = await fetch(url);
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const blob = await r.blob();
      triggerDownload(blob, filename);
    } catch (e) {
      toast('Download failed: ' + e.message, 'error');
    }
  },
  async loadMore() {
    GalleryPage.page += 1;
    await GalleryPage.refresh();
  },
};

// ---------------------------------------------------------------------------
// 12.4. DASHBOARD PAGE
// ---------------------------------------------------------------------------
const DashboardPage = {
  async refresh() {
    // Greeting
    if (Store.user) {
      const greet = Store.user.display_name || Store.user.email;
      $('#dash-greeting').textContent = `Welcome back, ${greet}.`;
    }
    // Load user stats
    try {
      const s = await api('GET', '/api/dashboard/stats');
      $('#kpi-total').textContent = s.total_jobs;
      $('#kpi-total-sub').textContent = s.today_jobs
        ? `${s.today_jobs} today`
        : '— today';
      $('#kpi-done').textContent = s.total_done;
      const totalNonPending = s.total_done + s.total_error;
      const success = totalNonPending > 0
        ? Math.round((s.total_done / totalNonPending) * 100)
        : 0;
      $('#kpi-done-sub').textContent = totalNonPending
        ? `${success}% success rate`
        : 'no jobs yet';
      $('#kpi-error').textContent = s.total_error;
      $('#kpi-error-sub').textContent = s.total_pending
        ? `${s.total_pending} pending/running`
        : '—';
      $('#kpi-output').textContent = fmt.bytes(s.total_output_bytes);
      $('#kpi-output-sub').textContent = `${s.total_outputs} files`;
      // Activity windows
      $('#kpi-today').textContent = s.today_jobs;
      $('#kpi-week').textContent = s.week_jobs;
      $('#kpi-month').textContent = s.month_jobs;
      // Most-used template
      if (s.most_used_template) {
        const tplName = s.most_used_template.replace(/_/g, ' ');
        $('#dash-template-card').innerHTML = `
          <div class="big-template">⭐ ${escapeHtml(tplName)}</div>
          <div class="preview-box">Aa</div>
          <p class="form-hint">Your most-used template across all completed jobs.</p>
        `;
      } else {
        $('#dash-template-card').innerHTML = `
          <div class="empty-state" style="padding:2rem 1rem;">
            <div class="empty-state-icon">⭐</div>
            <p class="empty-state-msg">รันงานสัก 1 งานเพื่อค้นหา template ที่คุณชอบ</p>
            <div class="empty-state-actions">
              <a href="#/new" class="empty-state-cta-primary">▶ เริ่มงานแรก</a>
            </div>
          </div>
        `;
      }
    } catch (e) {
      toast('Failed to load stats: ' + e.message, 'error');
    }
    // Recent activity
    try {
      const r = await api('GET', '/api/dashboard/recent?limit=8');
      const list = $('#dash-recent');
      if (!r.jobs || !r.jobs.length) {
        list.innerHTML = `
          <div class="empty-state" style="padding:2rem 1rem;">
            <div class="empty-state-icon">📭</div>
            <h3 class="empty-state-title">ยังไม่มีงาน</h3>
            <div class="empty-state-actions">
              <a href="#/new" class="empty-state-cta-primary">📤 อัปโหลดวิดีโอ</a>
            </div>
          </div>
        `;
      } else {
        list.innerHTML = r.jobs.map((j) => `
          <div class="dash-recent-row" data-id="${escapeHtml(j.id)}">
            <div class="dash-recent-time">${escapeHtml((j.created_at || '').slice(0, 16).replace('T', ' '))}</div>
            <div class="dash-recent-file" title="${escapeHtml(j.filename)}">${escapeHtml(j.filename || j.id.slice(0, 8))}</div>
            <div class="dash-recent-status">
              <span class="badge badge-${escapeHtml(j.status)}">${escapeHtml(j.status)}</span>
            </div>
          </div>
        `).join('');
        list.querySelectorAll('.dash-recent-row').forEach((row) => {
          row.addEventListener('click', () => {
            location.hash = `#/jobs/${row.dataset.id}`;
          });
        });
      }
    } catch (e) {
      // ignore
    }
    // Admin section
    if (Store.user && Store.user.role === 'admin') {
      $('#dash-admin').classList.remove('hidden');
      try {
        const a = await api('GET', '/api/dashboard/admin');
        $('#admin-users').textContent = a.total_users;
        $('#admin-jobs').textContent = a.total_jobs;
        $('#admin-output').textContent = fmt.bytes(a.total_output_bytes);
        const top = $('#admin-top-users');
        if (a.top_users && a.top_users.length) {
          const maxCnt = Math.max(...a.top_users.map((u) => u.job_count)) || 1;
          top.innerHTML = a.top_users.map((u) => `
            <div class="admin-top-user">
              <div>${escapeHtml(u.display_name || u.email)}<br><span style="color:var(--text-faint); font-size:0.75rem;">${escapeHtml(u.email)}</span></div>
              <div style="text-align:right; font-family:var(--mono);">${u.job_count}</div>
              <div class="admin-top-user-bar"><div style="width:${Math.max(4, (u.job_count / maxCnt) * 100)}%;"></div></div>
            </div>
          `).join('');
        } else {
          top.innerHTML = '<p class="form-hint">No users yet.</p>';
        }
      } catch (e) {
        // ignore
      }
    } else {
      $('#dash-admin').classList.add('hidden');
    }
  },
};

// ---------------------------------------------------------------------------
// 12.6. NORMALIZE PAGE (preprocess video before subtitle)
// ---------------------------------------------------------------------------
const NormalizePage = {
  inputPath: null,
  filename: null,
  size: 0,
  probe: null,

  refresh() {
    NormalizePage.loadDefaults().then(() => {
      // After server defaults, restore draft (if newer / non-empty)
      NormalizePage.restoreDraft();
    });
    NormalizePage.wireEvents();
    NormalizePage.wireDraftClear();
    NormalizePage.wireTrySample();
    NormalizePage.updateDraftIndicator();
    // Subscribe to draft save events
    Drafts.onChange('normalize', () => NormalizePage.updateDraftIndicator());
  },

  // Collect current normalize form state
  collectDraftState() {
    return {
      target_resolution: $('#norm-resolution')?.value || '',
      target_fps: $('#norm-fps')?.value || '',
      target_aspect: $('#norm-aspect')?.value || '',
      video_codec: $('#norm-codec')?.value || 'libx264',
      video_crf: $('#norm-crf')?.value || '18',
      audio_lufs: $('#norm-lufs')?.value || '',
      audio_sample_rate: $('#norm-sample-rate')?.value || '',
      audio_channels: $('#norm-channels')?.value || '',
      auto_color: $('#norm-auto-color')?.checked || false,
      brightness: $('#norm-brightness')?.value || '0',
      contrast: $('#norm-contrast')?.value || '1',
      saturation: $('#norm-saturation')?.value || '1',
      trim_start_sec: $('#norm-trim-start')?.value || '0',
      trim_end_sec: $('#norm-trim-end')?.value || '',
      remove_silence: $('#norm-remove-silence')?.checked || false,
      silence_threshold_db: $('#norm-silence-threshold')?.value || '-30',
      silence_min_duration_sec: $('#norm-silence-min')?.value || '0.5',
    };
  },

  applyDraftState(state) {
    if (!state) return;
    const fields = {
      'norm-resolution': state.target_resolution,
      'norm-fps': state.target_fps,
      'norm-aspect': state.target_aspect,
      'norm-codec': state.video_codec,
      'norm-crf': state.video_crf,
      'norm-lufs': state.audio_lufs,
      'norm-sample-rate': state.audio_sample_rate,
      'norm-channels': state.audio_channels,
      'norm-brightness': state.brightness,
      'norm-contrast': state.contrast,
      'norm-saturation': state.saturation,
      'norm-trim-start': state.trim_start_sec,
      'norm-trim-end': state.trim_end_sec,
      'norm-silence-threshold': state.silence_threshold_db,
      'norm-silence-min': state.silence_min_duration_sec,
    };
    for (const [id, val] of Object.entries(fields)) {
      const el = $('#' + id);
      if (el && val !== null && val !== undefined && val !== '') el.value = val;
    }
    if (typeof state.auto_color === 'boolean') $('#norm-auto-color').checked = state.auto_color;
    if (typeof state.remove_silence === 'boolean') $('#norm-remove-silence').checked = state.remove_silence;
  },

  saveDraft() {
    Drafts.debouncedSave('normalize', () => NormalizePage.collectDraftState(), 500);
  },

  restoreDraft() {
    const draft = Drafts.load('normalize');
    if (!draft) return;
    // Check if user has interacted (any input has a 'draft-restored' class we set on init)
    // If they haven't, restore draft over the server defaults
    const restored = Drafts._restored || {};
    if (restored['normalize']) {
      return; // already restored this session
    }
    restored['normalize'] = true;
    Drafts._restored = restored;
    NormalizePage.applyDraftState(draft.state);
    const age = Drafts.formatAge(draft.ageMs);
    toast(`📝 กู้คืน draft (${age})`, 'info', 3000);
  },

  wireDraftClear() {
    const btn = $('#normalize-clear-draft');
    if (!btn || btn.dataset.wired) return;
    btn.addEventListener('click', () => {
      if (!Drafts.has('normalize')) {
        toast('ไม่มี draft', 'info');
        return;
      }
      Drafts.clear('normalize');
      toast('🗑 ล้าง draft แล้ว', 'success');
    });
    btn.dataset.wired = '1';
  },

  wireTrySample() {
    const btn = $('#normalize-try-sample');
    if (!btn || btn.dataset.wired) return;
    btn.addEventListener('click', () => {
      // Apply sensible defaults: -16 LUFS, auto silence removal
      const set = (id, val) => { const el = $('#' + id); if (el) el.value = val; };
      const check = (id, val) => { const el = $('#' + id); if (el) el.checked = val; };
      set('norm-lufs', '-16');
      set('norm-crf', '20');
      check('norm-remove-silence', true);
      set('norm-silence-threshold', '-30');
      set('norm-silence-min', '0.5');
      // Trigger save (in case debounced didn't catch checkbox)
      NormalizePage.saveDraft();
      // Force a second save after a moment for any remaining
      setTimeout(() => NormalizePage.saveDraft(), 100);
      toast('▶ ใส่ค่าตัวอย่างแล้ว (LUFS -16 + ลบเสียงเงียบ)', 'success', 2500);
    });
    btn.dataset.wired = '1';
  },

  updateDraftIndicator() {
    const ind = $('#normalize-draft-indicator');
    if (!ind) return;
    const draft = Drafts.load('normalize');
    if (draft) {
      const age = Drafts.formatAge(draft.ageMs);
      ind.textContent = `💾 draft: ${age}`;
      ind.classList.remove('hidden');
    } else {
      ind.classList.add('hidden');
    }
  },

  async loadDefaults() {
    try {
      const r = await api('GET', '/api/normalize/defaults');
      const s = r.settings || {};
      $('#norm-resolution').value = s.target_resolution || '';
      $('#norm-fps').value = s.target_fps || '';
      $('#norm-aspect').value = s.target_aspect || '';
      $('#norm-codec').value = s.video_codec || 'libx264';
      $('#norm-crf').value = s.video_crf || 18;
      $('#norm-lufs').value = s.audio_lufs == null ? '' : String(s.audio_lufs);
      $('#norm-sample-rate').value = s.audio_sample_rate || '';
      $('#norm-channels').value = s.audio_channels || '';
      $('#norm-auto-color').checked = !!s.auto_color;
      $('#norm-brightness').value = s.brightness ?? 0;
      $('#norm-contrast').value = s.contrast ?? 1;
      $('#norm-saturation').value = s.saturation ?? 1;
      $('#norm-trim-start').value = s.trim_start_sec ?? 0;
      $('#norm-trim-end').value = s.trim_end_sec ?? '';
      $('#norm-remove-silence').checked = !!s.remove_silence;
      $('#norm-silence-threshold').value = s.silence_threshold_db ?? -30;
      $('#norm-silence-min').value = s.silence_min_duration_sec ?? 0.5;
    } catch (e) {
      // First load — defaults from backend will be empty, fine
    }
  },

  wireEvents() {
    // File picker
    const dz = $('#norm-dropzone');
    const fi = $('#norm-file-input');
    if (dz && !dz.dataset.normWired) {
      dz.addEventListener('click', () => fi.click());
      dz.addEventListener('dragover', (e) => { e.preventDefault(); dz.classList.add('drag'); });
      dz.addEventListener('dragleave', () => dz.classList.remove('drag'));
      dz.addEventListener('drop', (e) => {
        e.preventDefault();
        dz.classList.remove('drag');
        if (e.dataTransfer.files.length) NormalizePage.handleFile(e.dataTransfer.files[0]);
      });
      fi.addEventListener('change', (e) => {
        if (e.target.files.length) NormalizePage.handleFile(e.target.files[0]);
      });
      dz.dataset.normWired = '1';
    }
    // Buttons
    const previewBtn = $('#norm-preview');
    if (previewBtn && !previewBtn.dataset.wired) {
      previewBtn.addEventListener('click', () => NormalizePage.preview());
      previewBtn.dataset.wired = '1';
    }
    const runBtn = $('#norm-run');
    if (runBtn && !runBtn.dataset.wired) {
      runBtn.addEventListener('click', () => NormalizePage.run());
      runBtn.dataset.wired = '1';
    }
    const saveBtn = $('#norm-save-defaults');
    if (saveBtn && !saveBtn.dataset.wired) {
      saveBtn.addEventListener('click', () => NormalizePage.saveDefaults());
      saveBtn.dataset.wired = '1';
    }
    // Wire all normalize inputs to auto-save draft
    const NORM_FIELDS = [
      'norm-resolution', 'norm-fps', 'norm-aspect', 'norm-codec', 'norm-crf',
      'norm-lufs', 'norm-sample-rate', 'norm-channels',
      'norm-auto-color', 'norm-brightness', 'norm-contrast', 'norm-saturation',
      'norm-trim-start', 'norm-trim-end', 'norm-remove-silence',
      'norm-silence-threshold', 'norm-silence-min',
    ];
    NORM_FIELDS.forEach((id) => {
      const el = $('#' + id);
      if (!el || el.dataset.draftWired) return;
      const evt = el.type === 'checkbox' ? 'change' : 'input';
      el.addEventListener(evt, () => NormalizePage.saveDraft());
      el.dataset.draftWired = '1';
    });
  },

  buildSettings() {
    return {
      target_resolution: $('#norm-resolution').value || null,
      target_fps: $('#norm-fps').value ? Number($('#norm-fps').value) : null,
      target_aspect: $('#norm-aspect').value || null,
      video_codec: $('#norm-codec').value || 'libx264',
      video_crf: Number($('#norm-crf').value || 18),
      video_preset: 'fast',
      audio_lufs: $('#norm-lufs').value ? Number($('#norm-lufs').value) : null,
      audio_sample_rate: $('#norm-sample-rate').value ? Number($('#norm-sample-rate').value) : null,
      audio_channels: $('#norm-channels').value ? Number($('#norm-channels').value) : null,
      audio_bitrate: '192k',
      auto_color: $('#norm-auto-color').checked,
      brightness: Number($('#norm-brightness').value || 0),
      contrast: Number($('#norm-contrast').value || 1),
      saturation: Number($('#norm-saturation').value || 1),
      trim_start_sec: Number($('#norm-trim-start').value || 0),
      trim_end_sec: $('#norm-trim-end').value ? Number($('#norm-trim-end').value) : null,
      remove_silence: $('#norm-remove-silence').checked,
      silence_threshold_db: Number($('#norm-silence-threshold').value || -30),
      silence_min_duration_sec: Number($('#norm-silence-min').value || 0.5),
    };
  },

  async handleFile(file) {
    NormalizePage.filename = file.name;
    NormalizePage.size = file.size;
    $('#norm-upload-progress').classList.remove('hidden');
    $('#norm-upload-filename').textContent = file.name;
    $('#norm-upload-pct').textContent = '0%';
    $('#norm-upload-bar').style.width = '0%';
    $('#norm-probe').classList.add('hidden');
    $('#norm-result').classList.add('hidden');
    try {
      // Init upload
      const init = await api('POST', '/api/uploads/init', { filename: file.name, size: file.size });
      NormalizePage.uploadId = init.upload_id;
      // Upload chunk
      const bar = $('#norm-upload-bar');
      const pctEl = $('#norm-upload-pct');
      // Fake progress (single chunk)
      bar.style.width = '40%'; pctEl.textContent = '40%';
      const resp = await fetch(`${API}/api/uploads/${init.upload_id}/chunk?index=0`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${Store.accessToken}`, 'Content-Type': 'application/octet-stream' },
        body: file,
      });
      if (!resp.ok) throw new Error(`upload failed: ${resp.status}`);
      bar.style.width = '90%'; pctEl.textContent = '90%';
      // Complete (without creating a subtitle job — for normalize-only we use the
      // uploaded file directly via the input_path the server returns)
      const comp = await api('POST', `/api/uploads/${init.upload_id}/complete`, { filename: file.name });
      NormalizePage.inputPath = comp.input_path;
      bar.style.width = '100%'; pctEl.textContent = '100%';
      // Probe
      const probe = await api('POST', '/api/normalize/probe', { input_path: comp.input_path });
      NormalizePage.probe = probe;
      $('#norm-probe').classList.remove('hidden');
      $('#norm-probe-info').innerHTML = `
        <strong>${escapeHtml(file.name)}</strong> ·
        ${probe.width}×${probe.height} ·
        ${probe.fps.toFixed(2)} fps ·
        ${fmt.bytes(probe.size_bytes)} ·
        ${probe.duration_sec.toFixed(1)}s ·
        <span style="color:var(--text-faint)">video: ${escapeHtml(probe.video_codec)}, audio: ${escapeHtml(probe.audio_codec || 'none')}</span>
      `;
      // Enable buttons
      $('#norm-preview').disabled = false;
      $('#norm-run').disabled = false;
    } catch (e) {
      toast('Upload/probe failed: ' + e.message, 'error');
    }
  },

  async preview() {
    if (!NormalizePage.inputPath) return;
    $('#norm-result').classList.remove('hidden');
    $('#norm-result').innerHTML = 'Rendering 5s preview… (ffmpeg 2-pass)';
    try {
      const r = await api('POST', '/api/normalize/preview', {
        input_path: NormalizePage.inputPath,
        settings: NormalizePage.buildSettings(),
      });
      $('#norm-result').innerHTML = `
        <div class="form-hint">Preview ready: ${escapeHtml(r.preview_path)} (${fmt.bytes(r.size_bytes)}, ${r.duration_sec.toFixed(1)}s)</div>
        <video controls style="max-width:100%; margin-top:0.5rem; border-radius:var(--radius);" src="file://${r.preview_path}"></video>
      `;
    } catch (e) {
      $('#norm-result').innerHTML = `<div class="form-hint" style="color:var(--danger);">Preview failed: ${escapeHtml(e.message)}</div>`;
    }
  },

  async run() {
    if (!NormalizePage.inputPath) return;
    try {
      const r = await api('POST', '/api/normalize/run', {
        input_path: NormalizePage.inputPath,
        filename: NormalizePage.filename,
        settings: NormalizePage.buildSettings(),
      });
      // Clear draft on successful submit
      Drafts.clear('normalize');
      NormalizePage.updateDraftIndicator();
      toast(`Normalize job queued: ${r.job_id.slice(0, 8)}`, 'success');
      location.hash = `#/jobs/${r.job_id}`;
    } catch (e) {
      toast('Run failed: ' + e.message, 'error');
    }
  },

  async saveDefaults() {
    try {
      await api('POST', '/api/normalize/defaults', { settings: NormalizePage.buildSettings() });
      toast('Defaults saved', 'success');
    } catch (e) {
      toast('Save failed: ' + e.message, 'error');
    }
  },
};

// ---------------------------------------------------------------------------
// 13. DEVELOPER PAGE (API tokens + code snippets)
// ---------------------------------------------------------------------------
const DeveloperPage = {
  currentSnip: 'curl',
  revealedToken: null,

  refresh() {
    // Show API base URL
    const baseEl = $('#api-base-url');
    if (baseEl) baseEl.textContent = API;
    // Render the active code snippet
    DeveloperPage.renderSnippet();
    // Load tokens
    DeveloperPage.loadTokens();
  },

  // ---- Tokens ----
  async loadTokens() {
    const list = $('#token-list');
    if (!list) return;
    // UI/UX Pro Max Pattern 7: skeleton shimmer
    list.innerHTML = `
      <div class="skeleton-row"><div class="skeleton skeleton-avatar"></div><div class="skeleton-row-body"><div class="skeleton skeleton-line"></div><div class="skeleton skeleton-line medium"></div></div></div>
      <div class="skeleton-row"><div class="skeleton skeleton-avatar"></div><div class="skeleton-row-body"><div class="skeleton skeleton-line"></div><div class="skeleton skeleton-line medium"></div></div></div>
    `;
    try {
      const tokens = await api('GET', '/api/me/tokens');
      if (!tokens || !tokens.length) {
        list.innerHTML = `
          <div class="empty-state">
            <div class="empty-state-icon">🔑</div>
            <h3 class="empty-state-title">ยังไม่มี API Token</h3>
            <p class="empty-state-msg">สร้าง token เพื่อใช้เรียก AutoSu API จากภายนอก</p>
            <div class="empty-state-actions">
              <button class="empty-state-cta-primary" onclick="SettingsPage.newToken()">+ สร้าง Token ใหม่</button>
            </div>
          </div>
        `;
        return;
      }
      list.innerHTML = tokens.map(t => `
        <div class="token-item" data-id="${t.id}">
          <div class="token-item-meta">
            <div class="token-item-name">${escapeHtml(t.name)}</div>
            <div class="token-item-prefix">${escapeHtml(t.token_prefix)}…</div>
            <div class="token-item-time">
              Created ${escapeHtml(t.created_at.slice(0,19).replace('T',' '))}${t.last_used_at ? ' · last used ' + escapeHtml(t.last_used_at.slice(0,19).replace('T',' ')) : ' · never used'}
            </div>
          </div>
          <div class="token-item-actions">
            <button class="btn btn-danger btn-sm" data-action="revoke" data-id="${t.id}">Revoke</button>
          </div>
        </div>
      `).join('');
    } catch (e) {
      list.innerHTML = `<p class="form-hint" style="text-align:center; color:var(--danger);">Failed to load tokens: ${escapeHtml(e.message)}</p>`;
    }
  },

  async createToken() {
    const name = prompt('Name this token (e.g. "my-script", "ci-pipeline"):');
    if (!name) return;
    try {
      const created = await api('POST', '/api/me/tokens', { name: name.trim() });
      DeveloperPage.revealedToken = created;
      DeveloperPage.loadTokens();
      DeveloperPage.showRevealed(created);
      toast(`Token "${created.name}" created`, 'success');
    } catch (e) {
      toast('Failed to create token: ' + e.message, 'error');
    }
  },

  async revokeToken(id) {
    if (!confirm('Revoke this token? Any script using it will stop working immediately.')) return;
    try {
      await api('DELETE', `/api/me/tokens/${id}`);
      toast('Token revoked', 'success');
      DeveloperPage.loadTokens();
    } catch (e) {
      toast('Failed to revoke: ' + e.message, 'error');
    }
  },

  showRevealed(t) {
    const list = $('#token-list');
    const div = document.createElement('div');
    div.className = 'token-revealed';
    div.innerHTML = `
      <div class="token-revealed-label">
        ⚠️ Save this token now — you won't see it again!
        <button class="btn btn-primary btn-sm" data-action="copy-token">Copy</button>
      </div>
      <div class="token-revealed-value">${escapeHtml(t.token)}</div>
    `;
    list.parentElement.insertBefore(div, list);
    div.querySelector('[data-action="copy-token"]').addEventListener('click', () => {
      navigator.clipboard.writeText(t.token);
      toast('Copied!', 'success');
    });
    div.scrollIntoView({ behavior: 'smooth', block: 'center' });
  },

  // ---- Code snippets ----
  renderSnippet() {
    const code = $('#snippet-code');
    if (!code) return;
    code.textContent = DeveloperPage.snippet(DeveloperPage.currentSnip);
  },

  snippet(kind) {
    const token = '<YOUR_TOKEN>';
    const base = API;
    if (kind === 'curl') {
      return [
        '# 1. Init upload',
        `curl -X POST ${base}/api/uploads/init \\`,
        `  -H "Authorization: Bearer ${token}" \\`,
        `  -H "Content-Type: application/json" \\`,
        `  -d '{"filename":"myvideo.mp4","size":12345678}'`,
        '',
        '# 2. Upload the file (chunk 0)',
        `curl -X POST "${base}/api/uploads/<upload_id>/chunk?index=0" \\`,
        `  -H "Authorization: Bearer ${token}" \\`,
        `  -H "Content-Type: application/octet-stream" \\`,
        `  --data-binary @myvideo.mp4`,
        '',
        '# 3. Complete + queue the job',
        `curl -X POST ${base}/api/uploads/<upload_id>/complete \\`,
        `  -H "Authorization: Bearer ${token}" \\`,
        `  -H "Content-Type: application/json" \\`,
        `  -d '{"filename":"myvideo.mp4","settings":{"subtitle_template_id":"yellow_pop","model_name":"tiny","language":"th","ai_spellfix_before_burn":true}}'`,
        '',
        '# 4. Poll job status',
        `curl ${base}/api/jobs/<job_id> \\`,
        `  -H "Authorization: Bearer ${token}"`,
      ].join('\n');
    }
    if (kind === 'python') {
      return [
        'import requests',
        '',
        'API = "' + base + '"',
        'TOKEN = "<YOUR_TOKEN>"',
        'H = {"Authorization": f"Bearer {TOKEN}"}',
        '',
        '# 1. Init upload',
        'r = requests.post(f"{API}/api/uploads/init",',
        '    headers=H, json={"filename": "myvideo.mp4", "size": 12345678})',
        'upload_id = r.json()["upload_id"]',
        '',
        '# 2. Upload chunk',
        'with open("myvideo.mp4", "rb") as f:',
        '    requests.post(f"{API}/api/uploads/{upload_id}/chunk?index=0",',
        '        headers=H, data=f.read())',
        '',
        '# 3. Complete + queue',
        'r = requests.post(f"{API}/api/uploads/{upload_id}/complete",',
        '    headers=H, json={',
        '        "filename": "myvideo.mp4",',
        '        "settings": {',
        '            "subtitle_template_id": "yellow_pop",',
        '            "model_name": "tiny",',
        '            "language": "th",',
        '            "ai_spellfix_before_burn": True,',
        '        },',
        '    })',
        'job_id = r.json()["job_id"]',
        '',
        '# 4. Poll until done',
        'import time',
        'while True:',
        '    j = requests.get(f"{API}/api/jobs/{job_id}", headers=H).json()',
        '    print(j["status"], j.get("progress_pct", 0), "%")',
        '    if j["status"] in ("done", "error"):',
        '        break',
        '    time.sleep(3)',
        '',
        'print("Output:", j.get("output_zip_path"))',
      ].join('\n');
    }
    if (kind === 'js') {
      return [
        "const API = '" + base + "';",
        "const TOKEN = '<YOUR_TOKEN>';",
        'const H = { "Authorization": `Bearer ${TOKEN}` };',
        '',
        '// 1. Init upload',
        'const initRes = await fetch(`${API}/api/uploads/init`, {',
        '  method: "POST",',
        '  headers: { ...H, "Content-Type": "application/json" },',
        '  body: JSON.stringify({ filename: "myvideo.mp4", size: 12345678 }),',
        '});',
        'const { upload_id } = await initRes.json();',
        '',
        '// 2. Upload chunk (browser: use a File or Blob)',
        'const file = document.querySelector("#file").files[0];',
        'await fetch(`${API}/api/uploads/${upload_id}/chunk?index=0`, {',
        '  method: "POST",',
        '  headers: { ...H, "Content-Type": "application/octet-stream" },',
        '  body: file,',
        '});',
        '',
        '// 3. Complete + queue',
        'const compRes = await fetch(`${API}/api/uploads/${upload_id}/complete`, {',
        '  method: "POST",',
        '  headers: { ...H, "Content-Type": "application/json" },',
        '  body: JSON.stringify({',
        '    filename: "myvideo.mp4",',
        '    settings: {',
        '      subtitle_template_id: "yellow_pop",',
        '      model_name: "tiny",',
        '      language: "th",',
        '      ai_spellfix_before_burn: true,',
        '    },',
        '  }),',
        '});',
        'const { job_id } = await compRes.json();',
        '',
        '// 4. Poll',
        'while (true) {',
        '  const j = await (await fetch(`${API}/api/jobs/${job_id}`, { headers: H })).json();',
        '  console.log(j.status, j.progress_pct + "%");',
        '  if (j.status === "done" || j.status === "error") break;',
        '  await new Promise(r => setTimeout(r, 3000));',
        '}',
        'console.log("Output:", j.output_zip_path);',
      ].join('\n');
    }
    return '';
  },
};

// ---------------------------------------------------------------------------
// 14. BOOTSTRAP
// ---------------------------------------------------------------------------
async function main() {
  Theme.load();
  setupAuthScreen();
  Router.init();
  NewJobPage.init();
  Wizard.init();
  // Header buttons
  $('#btn-theme').addEventListener('click', (ev) => {
    // Tier B #3: single click = cycle, shift+click = open picker
    if (ev.shiftKey) {
      Theme.showPicker();
    } else {
      Theme.cycle();
    }
  });
  // Language switcher
  const btnLang = $('#btn-lang');
  if (btnLang) {
    btnLang.addEventListener('click', () => {
      const newLang = getLang() === 'th' ? 'en' : 'th';
      setLang(newLang);
      // Re-render current view
      const hash = location.hash || '#/dashboard';
      Router.go();
    });
  }
  // Apply i18n to current view
  applyTranslations();
  // Landing CTA: scroll to gallery
  const landingCta = $('#landing-cta-primary');
  if (landingCta) {
    landingCta.addEventListener('click', () => {
      location.hash = '#/new';
    });
  }
  // Gallery "load more" (auto when scrolling near bottom)
  if (location.hash === '#/gallery') {
    GalleryPage.page = 0;
    GalleryPage.refresh();
  }
  $('#btn-logout').addEventListener('click', () => Auth.logout());
  // Jobs list
  $('#btn-refresh-jobs').addEventListener('click', () => JobsList.refresh());
  // Job detail buttons
  $('#jd-download').addEventListener('click', () => JobDetail.download());
  $('#jd-cancel').addEventListener('click', () => JobDetail.cancel());
  $('#jd-retry').addEventListener('click', () => JobDetail.rerun());
  $('#jd-delete').addEventListener('click', () => JobDetail.deleteJob());
  // Cues editor + re-burn + export
  const jdExportSrt = $('#jd-export-srt');
  if (jdExportSrt) jdExportSrt.addEventListener('click', () => JobDetail.downloadSrt());
  const jdExportVtt = $('#jd-export-vtt');
  if (jdExportVtt) jdExportVtt.addEventListener('click', () => JobDetail.downloadVtt());
  const jdSaveCues = $('#jd-save-cues');
  if (jdSaveCues) jdSaveCues.addEventListener('click', () => JobDetail.saveCues());
  const jdCancelEdit = $('#jd-cancel-edit');
  if (jdCancelEdit) jdCancelEdit.addEventListener('click', () => JobDetail.cancelEdit());
  const jdReburn = $('#jd-reburn-btn');
  if (jdReburn) jdReburn.addEventListener('click', () => JobDetail.reburn());
  // Settings buttons
  $('#btn-save-profile').addEventListener('click', () => SettingsPage.saveProfile());
  $('#btn-save-autosu').addEventListener('click', () => SettingsPage.saveAutosu());
  // Developer page
  const devCreateBtn = $('#btn-create-token');
  if (devCreateBtn) devCreateBtn.addEventListener('click', () => DeveloperPage.createToken());
  const tokenListEl = $('#token-list');
  if (tokenListEl) {
    tokenListEl.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-action="revoke"]');
      if (btn) DeveloperPage.revokeToken(btn.dataset.id);
    });
  }
  // Snippet tabs
  const snipTabs = $('#snippet-tabs');
  if (snipTabs) {
    snipTabs.addEventListener('click', (e) => {
      const tab = e.target.closest('.snippet-tab');
      if (!tab) return;
      $$('.snippet-tab').forEach(t => t.classList.remove('active'));
      tab.classList.add('active');
      DeveloperPage.currentSnip = tab.dataset.snip;
      DeveloperPage.renderSnippet();
    });
  }
  const snipCopy = $('#snippet-copy');
  if (snipCopy) {
    snipCopy.addEventListener('click', () => {
      const code = $('#snippet-code');
      if (code) {
        navigator.clipboard.writeText(code.textContent);
        toast('Copied!', 'success');
      }
    });
  }
  // Generic copy buttons
  document.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-copy]');
    if (btn) {
      const el = document.getElementById(btn.dataset.copy);
      if (el) {
        navigator.clipboard.writeText(el.textContent);
        toast('Copied!', 'success');
      }
    }
  });
  // History page
  const histApply = $('#hist-apply');
  if (histApply) histApply.addEventListener('click', () => HistoryPage.applyFilters());
  const histReset = $('#hist-reset');
  if (histReset) histReset.addEventListener('click', () => HistoryPage.resetFilters());
  const histSearch = $('#hist-search');
  if (histSearch) {
    let t = null;
    histSearch.addEventListener('input', () => {
      clearTimeout(t);
      t = setTimeout(() => HistoryPage.applyFilters(), 400);
    });
  }
  const histSort = $('#hist-sort');
  if (histSort) histSort.addEventListener('change', () => HistoryPage.applyFilters());
  // Status/mode checkboxes — apply on change
  ['hist-status', 'hist-mode', 'hist-date'].forEach((name) => {
    document.addEventListener('change', (e) => {
      if (e.target.name === name) {
        // Show/hide custom date inputs
        if (e.target.name === 'hist-date' && e.target.value === 'custom') {
          $('#hist-date-from')?.classList.remove('hidden');
          $('#hist-date-to')?.classList.remove('hidden');
        } else if (e.target.name === 'hist-date' && e.target.value !== 'custom') {
          $('#hist-date-from')?.classList.add('hidden');
          $('#hist-date-to')?.classList.add('hidden');
        }
        HistoryPage.applyFilters();
      }
    });
  });
  const histDateFrom = $('#hist-date-from');
  if (histDateFrom) histDateFrom.addEventListener('change', () => HistoryPage.applyFilters());
  const histDateTo = $('#hist-date-to');
  if (histDateTo) histDateTo.addEventListener('change', () => HistoryPage.applyFilters());
  const histSelAll = $('#hist-select-all');
  if (histSelAll) {
    histSelAll.addEventListener('change', (e) => {
      const checked = e.target.checked;
      $$('.hist-check').forEach((cb) => {
        cb.checked = checked;
        if (checked) HistoryPage.selected.add(cb.dataset.id);
        else HistoryPage.selected.delete(cb.dataset.id);
      });
      HistoryPage.updateSelectionUI();
    });
  }
  const histRerun = $('#hist-rerun');
  if (histRerun) histRerun.addEventListener('click', () => HistoryPage.bulkRerun());
  const histDelete = $('#hist-delete');
  if (histDelete) histDelete.addEventListener('click', () => HistoryPage.bulkDelete());
  const histExport = $('#hist-export');
  if (histExport) histExport.addEventListener('click', () => HistoryPage.exportCsv());
  const histPrev = $('#hist-prev');
  if (histPrev) histPrev.addEventListener('click', () => { HistoryPage.page = Math.max(0, HistoryPage.page - 1); HistoryPage.load(); });
  const histNext = $('#hist-next');
  if (histNext) histNext.addEventListener('click', () => { HistoryPage.page += 1; HistoryPage.load(); });
  // Auth check
  Auth.load();
  if (Store.accessToken && Store.user) {
    await afterLogin();
  } else {
    // Auto-guest on first visit (no signup needed)
    try {
      const data = await api('POST', '/api/auth/guest', null, { noAuth: true });
      Auth.setSession(data);
      await afterLogin();
    } catch (err) {
      console.warn('Auto-guest failed; showing login screen:', err);
      showAuthScreen();
    }
  }
}

document.addEventListener('DOMContentLoaded', main);

// ---------------------------------------------------------------------------
// NOTIFICATIONS — Sprint 4 (A2)
// Browser notifications for job completion (requires user permission)
// ---------------------------------------------------------------------------
const Notif = {
  permission: 'default',
  sw: null,
  enabled: false,

  async init() {
    if (!('Notification' in window)) {
      console.warn('Browser does not support notifications');
      return;
    }
    this.permission = Notification.permission;

    // Register Service Worker for richer notifications (action buttons, etc.)
    if ('serviceWorker' in navigator) {
      try {
        const reg = await navigator.serviceWorker.register('/static/sw.js', { scope: '/' });
        this.sw = reg;
        console.log('SW registered:', reg.scope);
      } catch (e) {
        console.warn('SW registration failed:', e);
      }
    }

    // Restore preference
    try {
      const stored = localStorage.getItem('autosu_notif_enabled');
      this.enabled = stored === '1' && this.permission === 'granted';
    } catch {}
  },

  async requestPermission() {
    if (!('Notification' in window)) {
      toast('Browser ไม่รองรับ notifications', 'warn');
      return false;
    }
    if (this.permission === 'granted') {
      this.enabled = true;
      try { localStorage.setItem('autosu_notif_enabled', '1'); } catch {}
      return true;
    }
    const result = await Notification.requestPermission();
    this.permission = result;
    if (result === 'granted') {
      this.enabled = true;
      try { localStorage.setItem('autosu_notif_enabled', '1'); } catch {}
      // Test notification
      this.show('🎉 AutoSu', { body: 'เปิดใช้งาน notifications แล้ว — จะแจ้งเตือนเมื่อ job เสร็จ', tag: 'autosu-welcome' });
      toast('🔔 เปิดใช้งาน notifications', 'success');
      return true;
    }
    toast('❌ ปฏิเสธ notifications — เปิดในตั้งค่า browser', 'warn');
    return false;
  },

  disable() {
    this.enabled = false;
    try { localStorage.setItem('autosu_notif_enabled', '0'); } catch {}
    toast('🔕 ปิด notifications', 'info');
  },

  show(title, options = {}) {
    if (!this.enabled || this.permission !== 'granted') return null;
    const opts = {
      icon: '/static/favicon.ico',
      badge: '/static/favicon.ico',
      requireInteraction: false,
      ...options,
    };
    try {
      // Prefer SW notification (more reliable, survives page close)
      if (this.sw && this.sw.showNotification) {
        return this.sw.showNotification(title, opts);
      }
      return new Notification(title, opts);
    } catch (e) {
      console.warn('Notification failed:', e);
      return null;
    }
  },

  // Called from JobDetail when WS reports job complete
  notifyJobComplete(job) {
    const filename = job.input_filename || 'video';
    this.show('✅ Job เสร็จแล้ว!', {
      body: `${filename} — ${job.total_outputs || 1} outputs`,
      tag: `job-${job.id}`,
      data: { url: `/#/jobs/${job.id}` },
    });
  },
};

// Initialize notifications on page load
if ('Notification' in window) {
  Notif.init().then(() => {
    // Show in-app banner if user hasn't been asked yet
    setTimeout(() => {
      if (Notif.permission === 'default') {
        showNotifOptInBanner();
      }
    }, 5000); // wait 5s after page load
  });
}

function showNotifOptInBanner() {
  // Show a small dismissible banner
  if (document.getElementById('notif-optin-banner')) return;
  const banner = document.createElement('div');
  banner.id = 'notif-optin-banner';
  banner.className = 'notif-optin';
  banner.innerHTML = `
    <div class="notif-optin-text">
      <strong>🔔 เปิดการแจ้งเตือน</strong>
      <span>รับแจ้งเตือนเมื่อ job เสร็จ ไม่ต้อง refresh หน้า</span>
    </div>
    <div class="notif-optin-actions">
      <button class="btn btn-primary btn-sm" id="notif-optin-yes">เปิดใช้งาน</button>
      <button class="btn btn-ghost btn-sm" id="notif-optin-no">ไว้ทีหลัง</button>
    </div>
  `;
  document.body.appendChild(banner);
  // Animate in
  setTimeout(() => banner.classList.add('show'), 100);

  document.getElementById('notif-optin-yes').onclick = () => {
    Notif.requestPermission();
    banner.classList.remove('show');
    setTimeout(() => banner.remove(), 300);
  };
  document.getElementById('notif-optin-no').onclick = () => {
    banner.classList.remove('show');
    setTimeout(() => banner.remove(), 300);
  };
}

// ---------------------------------------------------------------------------
// WIZARD NAVIGATION — Sprint 3
// ---------------------------------------------------------------------------
const Wizard = {
  currentStep: 1,
  init() {
    // Bind stepper clicks
    document.addEventListener('click', (e) => {
      const stepBtn = e.target.closest('.wizard-step');
      if (stepBtn && !stepBtn.disabled) {
        const target = Number(stepBtn.dataset.step);
        if (target <= Wizard.maxReachedStep()) {
          Wizard.goToStep(target);
        }
      }
      const next = e.target.closest('.wizard-next');
      if (next) {
        const from = Number(next.dataset.from);
        Wizard.goToStep(from + 1);
      }
      const prev = e.target.closest('.wizard-prev');
      if (prev) {
        const from = Number(prev.dataset.from);
        Wizard.goToStep(from - 1);
      }
    });
    // Bind model radio buttons
    document.addEventListener('change', (e) => {
      if (e.target.name === 'opt-model-radio') {
        const sel = $('#opt-model');
        if (sel) sel.value = e.target.value;
        NewJobPage.refreshSubmit();
        NewJobPage.checkPreflight();
      }
    });
  },
  maxReachedStep() {
    // Track the max step user has unlocked
    return Number(document.getElementById('wizard-stepper')?.dataset?.max || 1);
  },
  setMaxStep(n) {
    const el = document.getElementById('wizard-stepper');
    if (el) el.dataset.max = String(Math.max(Number(el.dataset.max || 1), n));
  },
  goToStep(n) {
    n = Math.max(1, Math.min(7, n));
    Wizard.currentStep = n;
    // Hide all panels
    $$('[data-wizard-panel]').forEach((p) => p.style.display = 'none');
    // Show target panel
    const panel = document.querySelector(`[data-wizard-panel="${n}"]`);
    if (panel) panel.style.display = '';
    // Update stepper
    $$('.wizard-step').forEach((b) => {
      b.classList.toggle('active', Number(b.dataset.step) === n);
      const stepNum = Number(b.dataset.step);
      b.classList.toggle('done', stepNum < n);
    });
    // Trigger step-specific actions
    Wizard.onEnterStep(n);
  },
  onEnterStep(n) {
    if (n === 2) {
      // AI Analysis — re-trigger suggest if not already done
      NewJobPage.checkAiSuggest();
    } else if (n === 6) {
      // Preflight — re-run
      NewJobPage.checkPreflight();
    } else if (n === 7) {
      // Submit — show summary
      Wizard.renderSummary();
      NewJobPage.refreshSubmit();
    }
  },
  unlockStep(n) {
    const btn = document.querySelector(`.wizard-step[data-step="${n}"]`);
    if (btn) btn.disabled = false;
    Wizard.setMaxStep(n);
  },
  renderSummary() {
    const target = NewJobPage.queue.find((q) => q.status === 'pending' || q.status === 'done');
    const lang = $('#opt-language')?.value || 'auto';
    const pos = $('#opt-position')?.value || 'middle';
    const words = $('#opt-words')?.value || '4';
    const color = $('#opt-font-color')?.value || '#FFFFFF';
    const model = $('#opt-model')?.value || 'large';
    const spellfix = $('#opt-spellfix')?.checked ?? true;
    const tpl = Store.selectedTemplate || 'default';
    const tplObj = Store.templates.find((t) => t.id === tpl);
    const fileName = target?.file?.name || '(no file)';
    const fileSize = target?.file ? fmt.bytes(target.file.size) : '?';
    const el = $('#wizard-summary');
    if (!el) return;
    el.innerHTML = `
      <div class="summary-row"><span>📁 File:</span><strong>${escapeHtml(fileName)} (${fileSize})</strong></div>
      <div class="summary-row"><span>🎨 Style:</span><strong>${escapeHtml(tplObj?.name || tpl)}</strong></div>
      <div class="summary-row"><span>🌐 Language:</span><strong>${escapeHtml(lang)}</strong></div>
      <div class="summary-row"><span>📍 Position:</span><strong>${escapeHtml(pos)}</strong></div>
      <div class="summary-row"><span>📏 Max words/line:</span><strong>${escapeHtml(words)}</strong></div>
      <div class="summary-row"><span>🤖 Model:</span><strong>${escapeHtml(model)}</strong></div>
      <div class="summary-row"><span>✨ AI spellfix:</span><strong>${spellfix ? 'Yes' : 'No'}</strong></div>
      <div class="summary-row"><span>🖍 Font color:</span><strong style="color:${color}">${escapeHtml(color)}</strong></div>
    `;
  },
};

// Hook the wizard into the NewJobPage flow
const _origHandleFile = NewJobPage?.handleFile;
// Patch refreshSubmit to also advance wizard
const _origRefreshSubmit = NewJobPage?.refreshSubmit;
NewJobPage.refreshSubmit = function() {
  if (_origRefreshSubmit) _origRefreshSubmit.call(this);
  // If file is uploaded, unlock step 2
  const ok = this.queue.length > 0 && this.queue.some((q) => q.status === 'done');
  if (ok) {
    Wizard.unlockStep(2);
    // Auto-advance to step 2 when first file done
    if (Wizard.currentStep === 1) {
      setTimeout(() => Wizard.goToStep(2), 200);
    }
  }
  // Unlock final step whenever submit is enabled
  if (!$('#btn-submit-job')?.disabled) Wizard.unlockStep(7);
};
// Hook template selection to unlock step 4
const _origRenderTemplates = NewJobPage?.renderTemplates;
// After render, bind additional handler: when user picks template, unlock next
// (this is handled in the existing template card click via the existing click handler)

// Hook the preview apply to also unlock next step
const _origCheckAiSuggest = NewJobPage?.checkAiSuggest;
NewJobPage.checkAiSuggest = async function() {
  if (_origCheckAiSuggest) await _origCheckAiSuggest.call(this);
  // When AI suggest loads, unlock step 3
  if (this.aiSuggest.last) Wizard.unlockStep(3);
};


// ---------------------------------------------------------------------------
// TEMPLATE PREVIEW MODAL — Sprint 2 feature
// ---------------------------------------------------------------------------
let _previewModalEl = null;

function ensurePreviewModal() {
  if (_previewModalEl) return _previewModalEl;
  const div = document.createElement('div');
  div.id = 'tpl-preview-modal';
  div.className = 'modal-backdrop hidden';
  div.innerHTML = `
    <div class="modal-box tpl-preview-box">
      <div class="modal-header">
        <h3 id="tpl-preview-title">Template Preview</h3>
        <button class="btn btn-ghost btn-close-preview" type="button" aria-label="Close">×</button>
      </div>
      <div class="modal-body" id="tpl-preview-body">
        <div class="tpl-preview-loading">Loading preview…</div>
      </div>
      <div class="modal-footer">
        <span class="tpl-preview-meta" id="tpl-preview-meta"></span>
        <button class="btn btn-ghost btn-close-preview" type="button" data-i18n="common.close">Close</button>
      </div>
    </div>`;
  document.body.appendChild(div);
  // Close handlers
  div.addEventListener('click', (e) => {
    if (e.target === div || e.target.classList.contains('btn-close-preview')) {
      closeTemplatePreview();
    }
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !div.classList.contains('hidden')) closeTemplatePreview();
  });
  _previewModalEl = div;
  return div;
}

function openTemplatePreview(templateId, templateName) {
  const modal = ensurePreviewModal();
  const body = modal.querySelector('#tpl-preview-body');
  const title = modal.querySelector('#tpl-preview-title');
  const meta = modal.querySelector('#tpl-preview-meta');
  title.textContent = `▶ ${templateName} — Preview`;
  body.innerHTML = '<div class="tpl-preview-loading">⏳ Rendering 5s preview…</div>';
  meta.textContent = '';
  modal.classList.remove('hidden');
  // Use the current font color if available
  const fontColor = $('#opt-font-color')?.value || null;
  const url = new URL('/api/subtitle/preview/' + encodeURIComponent(templateId), location.origin);
  if (fontColor) url.searchParams.set('font_color', fontColor);
  fetch(url, { headers: { Authorization: `Bearer ${Store.accessToken}` } })
    .then((r) => r.json())
    .then((data) => {
      if (data.detail) throw new Error(data.detail);
      const fullUrl = data.url.startsWith('http') ? data.url : location.origin + data.url;
      body.innerHTML = `
        <video class="tpl-preview-video" controls autoplay loop muted playsinline>
          <source src="${escapeHtml(fullUrl)}" type="video/mp4" />
        </video>
        <p class="tpl-preview-note">Sample: 5s test pattern with "${escapeHtml(templateName)}" template applied</p>
      `;
      meta.textContent = `${(data.size_bytes/1024).toFixed(0)} KB · ${data.cached ? 'cached' : 'first render: ' + data.render_ms + 'ms'}`;
    })
    .catch((err) => {
      body.innerHTML = `<div class="tpl-preview-error">❌ ${escapeHtml(err.message || String(err))}</div>`;
    });
}

function closeTemplatePreview() {
  if (!_previewModalEl) return;
  _previewModalEl.classList.add('hidden');
  const body = _previewModalEl.querySelector('#tpl-preview-body');
  if (body) body.innerHTML = '<div class="tpl-preview-loading">Loading preview…</div>';
  // Stop any playing video
  const v = _previewModalEl.querySelector('video');
  if (v) v.pause();
}

// ===========================================================================
// 16. TIMELINE STUDIO PAGE
// ===========================================================================
const TimelinePage = {
  state: {
    jobId: null,
    clips: [],  // {file, status, clipIndex, cues, ...}
    currentClip: null,  // for editor
    token: null,
  },
  MAX_CLIPS: 5,

  async init() {
    console.log('[Timeline] init');
    this.state.token = localStorage.getItem('access_token') || '';
    this.setupDropzone();
    this.setupButtons();
    this.refreshList();
  },

  setupDropzone() {
    const dz = document.getElementById('tl-dropzone');
    const input = document.getElementById('tl-file-input');
    if (!dz || !input) return;

    ['dragenter', 'dragover'].forEach(ev => {
      dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.add('dragover'); });
    });
    ['dragleave', 'drop'].forEach(ev => {
      dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.remove('dragover'); });
    });
    dz.addEventListener('drop', e => {
      const files = Array.from(e.dataTransfer.files).filter(f => f.type.startsWith('video/'));
      this.handleFiles(files);
    });
    dz.addEventListener('click', () => input.click());
    input.addEventListener('change', e => {
      this.handleFiles(Array.from(e.target.files));
      e.target.value = '';
    });
  },

  setupButtons() {
    document.getElementById('tl-clear-btn')?.addEventListener('click', () => this.clearAll());
    document.getElementById('tl-process-btn')?.addEventListener('click', () => this.processAll());
    document.getElementById('tl-editor-close')?.addEventListener('click', () => this.closeEditor());
    document.getElementById('tl-add-cue-btn')?.addEventListener('click', () => this.addCue());
    document.getElementById('tl-save-cues-btn')?.addEventListener('click', () => this.saveCues());
    document.getElementById('tl-ai-fix-btn')?.addEventListener('click', () => this.aiFix());
    document.getElementById('tl-reburn-btn')?.addEventListener('click', () => this.reburn());
    document.getElementById('tl-export-selected-btn')?.addEventListener('click', () => this.exportSelected());
    document.getElementById('tl-export-all-btn')?.addEventListener('click', () => this.exportAll());
  },

  async handleFiles(files) {
    console.log('[Timeline] handleFiles called with', files.length, 'files');
    if (!files.length) return;
    const remaining = this.MAX_CLIPS - this.state.clips.length;
    if (remaining <= 0) {
      this.toast(`สูงสุด ${this.MAX_CLIPS} คลิป`, 'error');
      return;
    }
    const toUpload = files.slice(0, remaining);
    if (toUpload.length < files.length) {
      this.toast(`อัปโหลดได้แค่ ${remaining} คลิปเพิ่ม (สูงสุด ${this.MAX_CLIPS})`, 'warn');
    }
    // Create job if needed
    if (!this.state.jobId) {
      await this.createJob();
    }
    // Upload each
    for (let i = 0; i < toUpload.length; i++) {
      const clipIdx = this.state.clips.length + i;
      await this.uploadOneClip(toUpload[i], clipIdx);
    }
    this.refreshList();
  },

  async createJob() {
    console.log('[Timeline] createJob called');
    try {
      const resp = await fetch('/api/timeline/jobs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${this.state.token}` },
        body: JSON.stringify({ settings: { ai_spellfix_before_burn: true } })
      });
      console.log('[Timeline] createJob response:', resp.status);
      if (!resp.ok) {
        const errTxt = await resp.text();
        console.log('[Timeline] createJob err:', errTxt);
        throw new Error(`Create job failed: ${resp.status}`);
      }
      const data = await resp.json();
      console.log('[Timeline] job created:', data.id);
      this.state.jobId = data.id;
      this.state.clips = [];
      // Expose for E2E
      if (window.__autosu_store) {
        window.__autosu_store.timelineJobId = data.id;
      }
    } catch (e) {
      console.error('[Timeline] createJob error:', e);
      this.toast('Create job failed: ' + e.message, 'error');
    }
  },

  async uploadOneClip(file, clipIndex) {
    console.log('[Timeline] uploadOneClip:', file.name, 'idx:', clipIndex, 'jobId:', this.state.jobId);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const url = `/api/timeline/jobs/${this.state.jobId}/upload?clip_index=${clipIndex}`;
      const resp = await fetch(url, {
        method: 'POST',
        headers: { 'Authorization': `Bearer ${this.state.token}` },
        body: fd
      });
      console.log('[Timeline] upload response:', resp.status);
      if (!resp.ok) {
        const errTxt = await resp.text();
        console.log('[Timeline] upload err:', errTxt);
        throw new Error(errTxt);
      }
      const data = await resp.json();
      console.log('[Timeline] upload OK:', data);
      this.state.clips.push({
        clipIndex,
        file,
        id: data.id,
        filename: data.filename,
        fileSize: data.file_size,
        duration: data.duration_sec,
        status: data.status,
        cues: data.cues || [],
        outputPath: data.output_path,
      });
      this.renderUploadGrid();
    } catch (e) {
      console.error('[Timeline] upload error:', e);
      this.toast('Upload failed: ' + e.message, 'error');
    }
  },

  renderUploadGrid() {
    const grid = document.getElementById('tl-clips-grid');
    if (!grid) return;
    grid.innerHTML = '';
    for (let i = 0; i < this.MAX_CLIPS; i++) {
      const clip = this.state.clips[i];
      const div = document.createElement('div');
      div.className = 'tl-clip-slot' + (clip ? ' filled' : '');
      if (clip) {
        div.innerHTML = `
          <div class="tl-slot-num">คลิป ${i+1}</div>
          <div class="tl-slot-name">${this.escape(clip.file.name)}</div>
          <div class="tl-slot-size">${this.fmtSize(clip.file.size)}</div>
          <button class="tl-slot-remove" data-idx="${i}">×</button>
        `;
        div.querySelector('.tl-slot-remove').addEventListener('click', (e) => {
          e.stopPropagation();
          this.removeClip(i);
        });
      } else {
        div.innerHTML = `
          <div class="tl-slot-num">คลิป ${i+1}</div>
          <div class="tl-slot-name" style="color: var(--text-faint)">ว่าง</div>
        `;
      }
      grid.appendChild(div);
    }
    const actions = document.getElementById('tl-step-actions');
    if (actions) actions.style.display = this.state.clips.length > 0 ? 'flex' : 'none';
    const processBtn = document.getElementById('tl-process-btn');
    if (processBtn) processBtn.disabled = this.state.clips.length === 0;
  },

  async removeClip(clipIndex) {
    if (!this.state.jobId) return;
    try {
      const resp = await fetch(`/api/timeline/jobs/${this.state.jobId}/clips/${clipIndex}`, {
        method: 'DELETE',
        headers: { 'Authorization': `Bearer ${this.state.token}` }
      });
      if (resp.ok) {
        this.state.clips.splice(clipIndex, 1);
        this.renderUploadGrid();
      }
    } catch (e) {
      this.toast('Remove failed: ' + e.message, 'error');
    }
  },

  async clearAll() {
    if (!this.state.jobId) return;
    if (!confirm('ล้างคลิปทั้งหมด?')) return;
    try {
      await fetch(`/api/timeline/jobs/${this.state.jobId}`, {
        method: 'DELETE',
        headers: { 'Authorization': `Bearer ${this.state.token}` }
      });
      this.state.jobId = null;
      this.state.clips = [];
      this.renderUploadGrid();
      document.getElementById('tl-step-clips').style.display = 'none';
      document.getElementById('tl-step-export').style.display = 'none';
      this.toast('ล้างทั้งหมดแล้ว', 'success');
    } catch (e) {
      this.toast('Clear failed: ' + e.message, 'error');
    }
  },

  async processAll() {
    if (!this.state.jobId) return;
    const btn = document.getElementById('tl-process-btn');
    if (btn) {
      btn.disabled = true;
      btn.textContent = '⏳ กำลังประมวลผล...';
    }
    this.toast('ประมวลผลเริ่มแล้ว (AI transcription + Burn) — อาจใช้เวลา 2-5 นาที', 'info');
    try {
      const resp = await fetch(`/api/timeline/jobs/${this.state.jobId}/process`, {
        method: 'POST',
        headers: { 'Authorization': `Bearer ${this.state.token}` }
      });
      if (!resp.ok) {
        const err = await resp.text();
        throw new Error(err);
      }
      this.toast('ประมวลผลเสร็จ!', 'success');
      this.refreshList();
    } catch (e) {
      this.toast('Process failed: ' + e.message, 'error');
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = '🤖 ประมวลผลทั้งหมด (AI)';
      }
    }
  },

  async refreshList() {
    if (!this.state.jobId) {
      this.renderUploadGrid();
      return;
    }
    try {
      const resp = await fetch(`/api/timeline/jobs/${this.state.jobId}`, {
        headers: { 'Authorization': `Bearer ${this.state.token}` }
      });
      if (!resp.ok) return;
      const job = await resp.json();
      // Update local state from server
      if (job.clips) {
        this.state.clips = job.clips.map((c, idx) => {
          return {
            id: c.id,
            clipIndex: c.clip_index,
            filename: c.filename,
            fileSize: c.file_size,
            duration: c.duration_sec,
            status: c.status,
            cues: c.cues || [],
            outputPath: c.output_path,
            error: c.error,
          };
        });
      }
      this.renderUploadGrid();
      this.renderClipsList();
      this.renderExport();
    } catch (e) {
      console.error('refreshList error:', e);
    }
  },

  renderClipsList() {
    const list = document.getElementById('tl-clips-list');
    const step = document.getElementById('tl-step-clips');
    if (!list || !step) return;
    if (this.state.clips.length === 0) {
      step.style.display = 'none';
      return;
    }
    step.style.display = 'flex';
    list.innerHTML = '';
    this.state.clips.forEach((clip, i) => {
      const div = document.createElement('div');
      div.className = 'tl-clip-card';
      const dur = clip.duration ? clip.duration.toFixed(1) + 's' : '?';
      const size = this.fmtSize(clip.fileSize);
      div.innerHTML = `
        <input type="checkbox" class="tl-clip-checkbox" data-idx="${i}" ${clip.status === 'done' ? 'checked' : ''}>
        <div class="tl-clip-info">
          <div class="tl-clip-name">🎬 ${this.escape(clip.filename)}</div>
          <div class="tl-clip-meta">${dur} · ${size} · ${clip.cues ? clip.cues.length : 0} ซับ</div>
        </div>
        <div class="tl-clip-status ${clip.status}">${this.statusLabel(clip.status)}</div>
      `;
      div.querySelector('.tl-clip-checkbox').addEventListener('change', e => {
        clip._selected = e.target.checked;
      });
      div.addEventListener('click', (e) => {
        if (e.target.tagName === 'INPUT') return;
        this.openEditor(i);
      });
      list.appendChild(div);
    });
  },

  renderExport() {
    const step = document.getElementById('tl-step-export');
    if (!step) return;
    const hasAny = this.state.clips.some(c => c.status === 'done');
    step.style.display = hasAny ? 'flex' : 'none';
  },

  statusLabel(s) {
    return {pending: 'รอ', uploaded: 'อัปโหลดแล้ว', processing: 'กำลังทำ',
            done: 'เสร็จ', error: 'ผิดพลาด'}[s] || s;
  },

  async openEditor(clipIndex) {
    const clip = this.state.clips[clipIndex];
    if (!clip) return;
    this.state.currentClip = clip;
    const modal = document.getElementById('tl-editor-modal');
    modal.style.display = 'flex';
    document.getElementById('tl-editor-title').textContent = `Edit: ${clip.filename}`;
    document.getElementById('tl-editor-meta').textContent =
      `${clip.duration ? clip.duration.toFixed(1) + 's' : '?'} · ${this.fmtSize(clip.fileSize)} · status: ${clip.status}`;
    // Set video src
    const player = document.getElementById('tl-editor-player');
    player.src = `/api/timeline/jobs/${this.state.jobId}/download/${clip.filename}?t=${Date.now()}`;
    // Set status
    const status = document.getElementById('tl-editor-subs-status');
    if (clip.status === 'done' && clip.cues && clip.cues.length > 0) {
      status.textContent = `✅ AI แก้แล้ว · ${clip.cues.length} ข้อความ`;
    } else if (clip.cues && clip.cues.length > 0) {
      status.textContent = `${clip.cues.length} ข้อความ (ยังไม่ burn)`;
    } else {
      status.textContent = '⏳ ยังไม่มีซับ';
    }
    this.renderCues(clip.cues || []);
  },

  renderCues(cues) {
    const list = document.getElementById('tl-cues-list');
    if (!list) return;
    list.innerHTML = '';
    cues.forEach((cue, i) => {
      const [start, end, text] = cue;
      const div = document.createElement('div');
      div.className = 'tl-cue-row';
      div.innerHTML = `
        <div class="tl-cue-time">${this.fmtTime(start)} → ${this.fmtTime(end)}</div>
        <input type="text" class="tl-cue-input" data-idx="${i}" value="${this.escape(text || '')}" placeholder="ข้อความ...">
        <button class="tl-cue-del" data-idx="${i}">×</button>
      `;
      div.querySelector('.tl-cue-input').addEventListener('input', e => {
        cues[i][2] = e.target.value;
      });
      div.querySelector('.tl-cue-del').addEventListener('click', () => {
        cues.splice(i, 1);
        this.renderCues(cues);
      });
      list.appendChild(div);
    });
  },

  addCue() {
    if (!this.state.currentClip) return;
    if (!this.state.currentClip.cues) this.state.currentClip.cues = [];
    const last = this.state.currentClip.cues[this.state.currentClip.cues.length - 1];
    const start = last ? last[1] : 0;
    this.state.currentClip.cues.push([start, start + 2, '']);
    this.renderCues(this.state.currentClip.cues);
  },

  async saveCues() {
    if (!this.state.currentClip || !this.state.jobId) return;
    try {
      const resp = await fetch(`/api/timeline/jobs/${this.state.jobId}/clips/${this.state.currentClip.clipIndex}/subtitles`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${this.state.token}` },
        body: JSON.stringify({ cues: this.state.currentClip.cues })
      });
      if (!resp.ok) throw new Error(await resp.text());
      this.toast('บันทึกซับแล้ว', 'success');
    } catch (e) {
      this.toast('Save failed: ' + e.message, 'error');
    }
  },

  async aiFix() {
    if (!this.state.currentClip || !this.state.jobId) return;
    this.toast('AI แก้ใหม่: ต้อง re-process คลิปนี้', 'info');
    // Trigger re-process for this clip via /process
    try {
      await fetch(`/api/timeline/jobs/${this.state.jobId}/process`, {
        method: 'POST',
        headers: { 'Authorization': `Bearer ${this.state.token}` }
      });
      this.toast('AI แก้ใหม่เริ่มแล้ว', 'info');
      this.refreshList();
    } catch (e) {
      this.toast('AI fix failed: ' + e.message, 'error');
    }
  },

  async reburn() {
    if (!this.state.currentClip || !this.state.jobId) return;
    this.toast('Reburn เริ่มแล้ว', 'info');
    try {
      const resp = await fetch(`/api/timeline/jobs/${this.state.jobId}/clips/${this.state.currentClip.clipIndex}/reburn`, {
        method: 'POST',
        headers: { 'Authorization': `Bearer ${this.state.token}` }
      });
      if (!resp.ok) throw new Error(await resp.text());
      this.toast('Reburn เสร็จ!', 'success');
      this.refreshList();
    } catch (e) {
      this.toast('Reburn failed: ' + e.message, 'error');
    }
  },

  closeEditor() {
    document.getElementById('tl-editor-modal').style.display = 'none';
    this.state.currentClip = null;
  },

  async exportSelected() {
    const selected = this.state.clips.filter(c => c._selected !== false && c.status === 'done');
    if (selected.length === 0) {
      this.toast('เลือกคลิปอย่างน้อย 1', 'warn');
      return;
    }
    this.toast(`กำลัง export ${selected.length} คลิป...`, 'info');
    for (const c of selected) {
      this.downloadClip(c);
    }
  },

  async exportAll() {
    const done = this.state.clips.filter(c => c.status === 'done');
    if (done.length === 0) {
      this.toast('ไม่มีคลิปที่เสร็จ', 'warn');
      return;
    }
    this.toast(`กำลัง export ${done.length} คลิป...`, 'info');
    done.forEach(c => this.downloadClip(c));
  },

  downloadClip(clip) {
    if (!clip.outputPath) {
      this.toast('คลิปนี้ยังไม่มี output', 'error');
      return;
    }
    const filename = `clip_${String(clip.clipIndex).padStart(2, '0')}_burned.mp4`;
    const url = `/api/timeline/jobs/${this.state.jobId}/download/${encodeURIComponent(filename)}`;
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
  },

  fmtSize(bytes) {
    if (!bytes) return '0B';
    if (bytes < 1024) return bytes + 'B';
    if (bytes < 1024*1024) return (bytes/1024).toFixed(1) + 'KB';
    if (bytes < 1024*1024*1024) return (bytes/1024/1024).toFixed(1) + 'MB';
    return (bytes/1024/1024/1024).toFixed(2) + 'GB';
  },

  fmtTime(s) {
    if (s == null) return '00:00';
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const sec = Math.floor(s % 60);
    const ms = Math.floor((s - Math.floor(s)) * 1000);
    return `${String(h).padStart(2,'0')}:${String(m).padStart(2,'0')}:${String(sec).padStart(2,'0')}.${String(ms).padStart(3,'0')}`;
  },

  escape(s) {
    return String(s || '').replace(/[<>&"]/g, c => ({'<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;'})[c]);
  },

  toast(msg, type) {
    if (window.Toast && window.Toast.show) {
      window.Toast.show(msg, type);
    } else {
      console.log('[Toast]', msg);
    }
  }
};

window.TimelinePage = TimelinePage;


// Expose for E2E tests
window.__autosu_api = api;
window.__autosu_store = Store;
window.__autosu_ratelimit_ui = UIRateLimit;

// =========================================================================
// EditCuesPage — in-browser subtitle editor (Tier-2 #6)
// Save cues to cues_edited.json → retry-phase burn uses them (no re-ASR)
// =========================================================================
const EditCuesPage = {
  currentJobId: null,
  cues: [],
  originalCues: [],
  source: 'original',
  dirty: false,
  isSplitting: false,  // prevent recursive event handlers

  /**
   * Open the editor for a job.
   * @param {string} jobId
   * @param {string} [parentJobId] — original job (to go back to)
   */
  async open(jobId, parentJobId) {
    EditCuesPage.currentJobId = jobId;
    EditCuesPage._parentJobId = parentJobId;
    $('#ec-job-id').textContent = jobId.slice(0, 12);
    EditCuesPage.dirty = false;
    EditCuesPage._loadAndRender();
  },

  async _loadAndRender() {
    const jobId = EditCuesPage.currentJobId;
    $('#ec-source').textContent = '⏳ loading...';
    try {
      // 1. Load file info
      const info = await api('GET', `/api/jobs/${jobId}/cues/files`);
      $('#ec-source').textContent = info.has_edited
        ? '✏️ edited'
        : (info.has_original ? '📄 original' : '⚠️ no cues');
      // 2. Load cues
      const data = await api('GET', `/api/jobs/${jobId}/cues`);
      EditCuesPage.cues = (data.cues || []).map((c) => ({
        start: Number(c.start),
        end: Number(c.end),
        text: String(c.text || ''),
      }));
      EditCuesPage.originalCues = JSON.parse(JSON.stringify(EditCuesPage.cues));
      EditCuesPage.source = data.source;
      EditCuesPage.dirty = false;
      EditCuesPage._render();
    } catch (e) {
      $('#ec-source').textContent = '❌ error';
      $('#ec-cues').innerHTML = `<p class="form-hint error">Failed to load: ${escapeHtml(e.message)}</p>`;
    }
  },

  _render() {
    const list = $('#ec-cues');
    if (!EditCuesPage.cues.length) {
      list.innerHTML = '<p class="form-hint" style="text-align:center; padding:1rem;">No cues — run the job first or add a cue below.</p>';
    } else {
      list.innerHTML = EditCuesPage.cues.map((c, i) => `
        <div class="ec-cue" data-i="${i}">
          <div class="ec-cue-head">
            <span class="ec-cue-idx">#${i + 1}</span>
            <input type="number" class="ec-time ec-start" data-i="${i}" data-field="start"
                   value="${c.start.toFixed(3)}" step="0.01" min="0" />
            <span>→</span>
            <input type="number" class="ec-time ec-end" data-i="${i}" data-field="end"
                   value="${c.end.toFixed(3)}" step="0.01" min="0" />
            <span class="ec-cue-dur">${(c.end - c.start).toFixed(2)}s</span>
          </div>
          <div class="ec-cue-body">
            <textarea class="ec-text" data-i="${i}" data-field="text" rows="2" placeholder="Subtitle text...">${escapeHtml(c.text)}</textarea>
          </div>
          <div class="ec-cue-actions">
            <button class="btn btn-ghost btn-sm" data-action="split" data-i="${i}" title="Split at midpoint">🔀 Split</button>
            ${i < EditCuesPage.cues.length - 1 ? `<button class="btn btn-ghost btn-sm" data-action="merge" data-i="${i}" title="Merge with next">🔗 Merge→</button>` : ''}
            <button class="btn btn-ghost btn-sm" data-action="up" data-i="${i}" ${i === 0 ? 'disabled' : ''} title="Move up">↑</button>
            <button class="btn btn-ghost btn-sm" data-action="down" data-i="${i}" ${i === EditCuesPage.cues.length - 1 ? 'disabled' : ''} title="Move down">↓</button>
            <button class="btn btn-ghost btn-sm ec-danger" data-action="del" data-i="${i}" title="Delete">🗑</button>
          </div>
        </div>
      `).join('');
    }
    EditCuesPage._wireCueEvents();
    EditCuesPage._updateStatus();
  },

  _wireCueEvents() {
    // Field edits
    document.querySelectorAll('#ec-cues .ec-time, #ec-cues .ec-text').forEach((el) => {
      el.addEventListener('input', (e) => {
        const i = Number(e.target.dataset.i);
        const field = e.target.dataset.field;
        if (field === 'start' || field === 'end') {
          const v = parseFloat(e.target.value);
          if (!isNaN(v)) {
            EditCuesPage.cues[i][field] = v;
            EditCuesPage.dirty = true;
            // Update duration display
            const dur = EditCuesPage.cues[i].end - EditCuesPage.cues[i].start;
            const row = e.target.closest('.ec-cue');
            if (row) row.querySelector('.ec-cue-dur').textContent = dur.toFixed(2) + 's';
            EditCuesPage._updateStatus();
          }
        } else if (field === 'text') {
          EditCuesPage.cues[i].text = e.target.value;
          EditCuesPage.dirty = true;
          EditCuesPage._updateStatus();
        }
      });
    });
    // Action buttons
    document.querySelectorAll('#ec-cues [data-action]').forEach((btn) => {
      btn.addEventListener('click', (e) => {
        const i = Number(btn.dataset.i);
        const action = btn.dataset.action;
        if (action === 'split') EditCuesPage.splitCue(i);
        else if (action === 'merge') EditCuesPage.mergeCue(i);
        else if (action === 'del') EditCuesPage.deleteCue(i);
        else if (action === 'up') EditCuesPage.moveCue(i, -1);
        else if (action === 'down') EditCuesPage.moveCue(i, 1);
      });
    });
  },

  splitCue(i) {
    const c = EditCuesPage.cues[i];
    if (!c) return;
    const mid = (c.start + c.end) / 2;
    if (mid <= c.start || mid >= c.end) {
      toast('Cannot split: cue too short', 'error');
      return;
    }
    const newCue = { start: mid, end: c.end, text: c.text };
    EditCuesPage.cues[i] = { start: c.start, end: mid, text: c.text };
    EditCuesPage.cues.splice(i + 1, 0, newCue);
    EditCuesPage.dirty = true;
    EditCuesPage._render();
    toast('Cue split at midpoint', 'success');
  },

  mergeCue(i) {
    if (i >= EditCuesPage.cues.length - 1) return;
    const a = EditCuesPage.cues[i];
    const b = EditCuesPage.cues[i + 1];
    if (!a || !b) return;
    if (!confirm(`Merge cue #${i + 1} and #${i + 2}?\n\n"${a.text}" + "${b.text}"`)) return;
    EditCuesPage.cues[i] = {
      start: a.start,
      end: b.end,
      text: (a.text + ' ' + b.text).trim(),
    };
    EditCuesPage.cues.splice(i + 1, 1);
    EditCuesPage.dirty = true;
    EditCuesPage._render();
    toast('Cues merged', 'success');
  },

  deleteCue(i) {
    const c = EditCuesPage.cues[i];
    if (!c) return;
    if (!confirm(`Delete cue #${i + 1}?\n\n"${c.text}"`)) return;
    EditCuesPage.cues.splice(i, 1);
    EditCuesPage.dirty = true;
    EditCuesPage._render();
    toast('Cue deleted', 'success');
  },

  moveCue(i, dir) {
    const j = i + dir;
    if (j < 0 || j >= EditCuesPage.cues.length) return;
    const tmp = EditCuesPage.cues[i];
    EditCuesPage.cues[i] = EditCuesPage.cues[j];
    EditCuesPage.cues[j] = tmp;
    EditCuesPage.dirty = true;
    EditCuesPage._render();
  },

  addCue() {
    const last = EditCuesPage.cues[EditCuesPage.cues.length - 1];
    const start = last ? last.end : 0;
    EditCuesPage.cues.push({ start, end: start + 2, text: '' });
    EditCuesPage.dirty = true;
    EditCuesPage._render();
    // Scroll to new cue
    setTimeout(() => {
      const last = document.querySelectorAll('.ec-cue');
      if (last.length) last[last.length - 1].scrollIntoView({ behavior: 'smooth', block: 'end' });
    }, 50);
    toast('Cue added', 'success');
  },

  _updateStatus() {
    const status = $('#ec-status');
    if (status) {
      const n = EditCuesPage.cues.length;
      const dirty = EditCuesPage.dirty ? ' • มีการเปลี่ยนแปลง' : '';
      status.textContent = `${n} cues${dirty}`;
    }
  },

  _validate() {
    // Sort by start + check end > start
    const errors = [];
    EditCuesPage.cues.forEach((c, i) => {
      if (!(c.end > c.start)) errors.push(`Cue #${i + 1}: end must be > start`);
    });
    if (EditCuesPage.cues.length === 0) errors.push('At least 1 cue required');
    return errors;
  },

  _sortByStart() {
    EditCuesPage.cues.sort((a, b) => a.start - b.start);
  },

  async save(reburn) {
    const errs = EditCuesPage._validate();
    if (errs.length) {
      toast('Validation: ' + errs[0], 'error');
      return;
    }
    EditCuesPage._sortByStart();
    EditCuesPage._render();
    const jobId = EditCuesPage.currentJobId;
    const btn = reburn ? '#ec-save-reburn' : '#ec-save';
    const label = reburn ? 'Save & Re-burn' : 'Save';
    $(btn).disabled = true;
    $(btn).textContent = '⏳ ' + label + '...';
    try {
      // 1. Save cues
      const r = await api('PUT', `/api/jobs/${jobId}/cues`, {
        cues: EditCuesPage.cues,
        source: 'edited',
      });
      EditCuesPage.dirty = false;
      EditCuesPage.originalCues = JSON.parse(JSON.stringify(EditCuesPage.cues));
      EditCuesPage.source = 'edited';
      $('#ec-source').textContent = '✏️ edited';
      toast('✅ Cues saved', 'success');
      if (reburn) {
        // 2. Trigger re-burn
        const retry = await api('POST', `/api/jobs/${jobId}/retry-phase`, { phase: 'burn' });
        toast(`🔥 Re-burn queued: ${retry.job_id.slice(0, 8)}`, 'success');
        location.hash = `#/jobs/${retry.job_id}`;
      } else {
        EditCuesPage._updateStatus();
      }
    } catch (e) {
      toast(label + ' failed: ' + e.message, 'error');
    } finally {
      $(btn).disabled = false;
      $(btn).textContent = reburn ? '🔥 Save & Re-burn' : '💾 Save';
    }
  },

  async revert() {
    if (!confirm('Revert all edits? This will delete cues_edited.json.')) return;
    const jobId = EditCuesPage.currentJobId;
    try {
      await api('DELETE', `/api/jobs/${jobId}/cues`);
      toast('Reverted to original', 'success');
      EditCuesPage._loadAndRender();
    } catch (e) {
      toast('Revert failed: ' + e.message, 'error');
    }
  },

  wireOnce() {
    if (EditCuesPage._wired) return;
    EditCuesPage._wired = true;
    $('#ec-add-cue')?.addEventListener('click', () => EditCuesPage.addCue());
    $('#ec-save')?.addEventListener('click', () => EditCuesPage.save(false));
    $('#ec-save-reburn')?.addEventListener('click', () => EditCuesPage.save(true));
    $('#ec-revert')?.addEventListener('click', () => EditCuesPage.revert());
  },
};

