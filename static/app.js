/* =====================================================================
   AutoSu Studio — vanilla JS frontend
   ===================================================================== */

// ---------------------------------------------------------------------------
// 1. CONFIG & STATE
// ---------------------------------------------------------------------------
const API = window.location.origin;
const LS_KEY = 'autosu_auth_v1';
const THEME_KEY = 'autosu_theme_v1';

const Store = {
  user: null,
  accessToken: null,
  refreshToken: null,
  currentView: 'new',
  templates: [],
  defaults: null,
  features: {
    guest: false,
    gallery: false,
    webhooks: false,
    realtime: false,
    spellfix: false,
    availableModels: [],
    maxUploadBytes: 500 * 1024 * 1024,
  },
  // Active upload tracking
  activeUpload: null,  // { upload_id, filename, size, file, xhr }
  selectedTemplate: 'yellow_pop',
  lastRequestId: null,
  lastResponseRequestId: null,
};

const Evidence = {
  pending: new Map(),
  next(path = '') {
    const uuid = globalThis.crypto?.randomUUID?.()
      || `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
    const requestId = `ui-${uuid}`;
    Store.lastRequestId = requestId;
    Store.lastResponseRequestId = null;
    Evidence.lastPath = String(path || '');
    Evidence.lastAt = new Date().toISOString();
    Evidence.pending.set(requestId, { path: Evidence.lastPath, at: Evidence.lastAt });
    if (Evidence.pending.size > 64) {
      Evidence.pending.delete(Evidence.pending.keys().next().value);
    }
    return requestId;
  },
  headers(path, headers = {}) {
    const requestId = Evidence.next(path);
    return { ...headers, 'X-Request-ID': requestId };
  },
  record(resp) {
    const echoed = resp?.headers?.get?.('X-Request-ID') || null;
    Store.lastResponseRequestId = echoed;
    if (echoed) {
      const meta = Evidence.pending.get(echoed);
      Store.lastRequestId = echoed;
      if (meta) {
        Evidence.lastPath = meta.path;
        Evidence.lastAt = meta.at;
      }
      Evidence.pending.delete(echoed);
    }
    return resp;
  },
  snapshot() {
    return {
      request_id: Store.lastRequestId,
      response_request_id: Store.lastResponseRequestId,
      request_id_match: Boolean(Store.lastRequestId)
        && Store.lastRequestId === Store.lastResponseRequestId,
      path: Evidence.lastPath || '',
      at: Evidence.lastAt || '',
    };
  },
};

Object.defineProperty(window, 'AutoSuEvidence', {
  value: Object.freeze({ getLastRequest: () => ({ ...Evidence.snapshot() }) }),
  configurable: false,
  writable: false,
});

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
// 3. API CLIENT (with auto-refresh)
// ---------------------------------------------------------------------------
async function api(method, path, body = null, options = {}) {
  const url = path.startsWith('http') ? path : `${API}${path}`;
  const init = { method, headers: Evidence.headers(path, options.headers || {}) };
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
  let resp = Evidence.record(await fetch(url, init));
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
    try {
      const data = await resp.json();
      detail = data.detail ?? data.message ?? JSON.stringify(data);
    } catch {}
    throw new ApiError(resp.status, detail);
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

async function loadPublicConfig() {
  try {
    const config = await api('GET', '/api/config', null, { noAuth: true });
    Store.features = {
      guest: config.guest_enabled === true,
      gallery: config.gallery_enabled === true,
      webhooks: config.webhooks_enabled === true,
      realtime: config.realtime_enabled === true,
      spellfix: config.spellfix_enabled === true
        || config.capabilities?.ai_spellfix === true
        || config.provider_capabilities?.ai_spellfix === true,
      availableModels: Array.isArray(config.available_models)
        ? config.available_models.map((value) => String(value))
        : [],
      maxUploadBytes: Number(config.max_upload_bytes) > 0
        ? Number(config.max_upload_bytes)
        : Store.features.maxUploadBytes,
    };
  } catch (error) {
    console.warn('Public config unavailable; optional features remain disabled.', error);
  }
}

async function apiFetch(path, options = {}, { noAuth = false } = {}) {
  const url = path instanceof URL
    ? path.toString()
    : (String(path).startsWith('http') ? String(path) : `${API}${path}`);
  const evidencePath = path instanceof URL ? path.pathname : String(path);
  const headers = Evidence.headers(evidencePath, options.headers || {});
  if (Store.accessToken && !noAuth && !headers.Authorization) {
    headers.Authorization = `Bearer ${Store.accessToken}`;
  }
  return Evidence.record(await fetch(url, { ...options, headers }));
}

async function tryRefresh() {
  if (!Store.refreshToken) return false;
  try {
    const resp = Evidence.record(await fetch(`${API}/api/auth/refresh`, {
      method: 'POST',
      headers: Evidence.headers('/api/auth/refresh', { 'Content-Type': 'application/json' }),
      body: JSON.stringify({ refresh_token: Store.refreshToken }),
    }));
    if (!resp.ok) return false;
    const data = await resp.json();
    Store.accessToken = data.access_token;
    Store.refreshToken = data.refresh_token || Store.refreshToken;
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
    try {
      if (Store.refreshToken) {
        await api('POST', '/api/auth/logout', { refresh_token: Store.refreshToken }, { noAuth: true });
      }
    } catch {}
    Store.user = null;
    Store.accessToken = null;
    Store.refreshToken = null;
    JobDetail.stopPolling();
    JobDetail.releaseMedia();
    JobDetail.currentJobId = null;
    localStorage.removeItem(LS_KEY);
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
// 6. VIEW ROUTER (hash-based)
// ---------------------------------------------------------------------------
const Router = {
  routes: {
    '#/dashboard': 'view-dashboard',
    '#/new': 'view-new',
    '#/jobs': 'view-jobs',
    '#/jobs/': 'view-jobs',
    '#/history': 'view-history',
    '#/normalize': 'view-normalize',
    '#/settings': 'view-settings',
    '#/developer': 'view-developer',
  },
  init() {
    window.addEventListener('hashchange', Router.go);
    document.addEventListener('click', (e) => {
      const a = e.target.closest('a[href^="#/"]');
      if (a) {
        e.preventDefault();
        location.hash = a.getAttribute('href');
        closeMobileMenu();
      }
      const back = e.target.closest('[data-route]');
      if (back) {
        e.preventDefault();
        location.hash = `#/${back.dataset.route}`;
      }
    });
  },
  go() {
    const hash = location.hash || '#/dashboard';
    if (hash.startsWith('#/jobs/') && hash !== '#/jobs/' && hash.length > 7) {
      const jobId = hash.substring(7);
      showView('view-job-detail');
      JobDetail.open(jobId);
      Router.activateNav(null);
      return;
    }
    JobDetail.stopPolling();
    JobDetail.releaseMedia();
    JobDetail.currentJobId = null;
    if (!Router.routes[hash]) {
      location.hash = '#/new';
      return;
    }
    const viewId = Router.routes[hash];
    showView(viewId);
    Store.currentView = viewId;
    Router.activateNav(hash);
    // Lazy-load
    if (viewId === 'view-jobs') JobsList.refresh();
    if (viewId === 'view-settings') SettingsPage.refresh();
    if (viewId === 'view-developer') DeveloperPage.refresh();
    if (viewId === 'view-history') HistoryPage.refresh();
    if (viewId === 'view-normalize') NormalizePage.refresh();
    if (viewId === 'view-dashboard') DashboardPage.refresh();
    // Re-apply i18n on view change (in case dynamic content)
    applyTranslations();
  },
  activateNav(hash) {
    $$('.nav-link').forEach((a) => {
      const route = a.dataset.route;
      const active = `#/${route}` === hash
        || (route === 'new' && hash === '#/normalize')
        || (route === 'jobs' && (hash === '#/history' || hash?.startsWith('#/jobs/')))
        || (route === 'settings' && hash === '#/developer');
      a.classList.toggle('active', active);
      if (active) a.setAttribute('aria-current', 'page');
      else a.removeAttribute('aria-current');
    });
    closeMobileMenu();
  },
};

function showView(id) {
  $$('.view').forEach((v) => v.classList.add('hidden'));
  const el = document.getElementById(id);
  if (el) el.classList.remove('hidden');
}

function closeMobileMenu() {
  const nav = $('#app-nav');
  const button = $('#btn-menu');
  nav?.classList.remove('open');
  button?.setAttribute('aria-expanded', 'false');
}

function toggleMobileMenu() {
  const nav = $('#app-nav');
  const button = $('#btn-menu');
  if (!nav || !button) return;
  const open = !nav.classList.contains('open');
  nav.classList.toggle('open', open);
  button.setAttribute('aria-expanded', String(open));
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
  const logoutBtn = $('#btn-logout');
  if (logoutBtn) logoutBtn.textContent = t('auth.logout.label');
  Router.go();
}

function setupAuthScreen() {
  let mode = 'login';
  const setMode = (m) => {
    mode = m;
    $$('.auth-tab').forEach((t) => {
      const selected = t.dataset.tab === m;
      t.classList.toggle('active', selected);
      t.setAttribute('aria-selected', String(selected));
      t.tabIndex = selected ? 0 : -1;
    });
    $('#auth-display-name-field').style.display = m === 'register' ? 'flex' : 'none';
    $('#auth-submit').textContent = m === 'register' ? 'Create Account' : 'Sign In';
    $('#auth-error').textContent = '';
    $('#auth-form').reset();
  };
  const authTabs = $$('.auth-tab');
  authTabs.forEach((tab, index) => {
    tab.addEventListener('click', () => setMode(tab.dataset.tab));
    tab.addEventListener('keydown', (event) => {
      if (!['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
      event.preventDefault();
      const delta = event.key === 'ArrowRight' ? 1 : -1;
      const next = authTabs[(index + delta + authTabs.length) % authTabs.length];
      setMode(next.dataset.tab);
      next.focus();
    });
  });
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
    NewJobPage.applyDefaults(Store.defaults);
  } catch (err) {
    console.error('Failed to load autosu settings:', err);
  }
  showApp();
  NewJobPage.renderTemplates();
}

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
    dz.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        input.click();
      }
    });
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
      });
    });
    // Submit
    $('#btn-submit-job').addEventListener('click', NewJobPage.submit);
  },
  applyDefaults(defaults = {}) {
    const assignValue = (id, value) => {
      const el = $(`#${id}`);
      if (el && value !== undefined && value !== null) el.value = String(value);
    };
    const installedModels = Store.features.availableModels;
    let defaultModel = defaults.model_name || 'pathumma';
    if (installedModels.length && !installedModels.includes(defaultModel)) {
      defaultModel = installedModels.includes('small') ? 'small' : installedModels[0];
    }
    assignValue('opt-model', defaultModel);
    assignValue('opt-language', defaults.language || 'th');
    assignValue('opt-position', defaults.position || 'middle');
    assignValue('opt-words', defaults.max_words_per_line ?? 4);
    assignValue('opt-font-color', defaults.font_color || '#FFE84D');
    const spellfix = $('#opt-spellfix');
    if (spellfix) {
      spellfix.disabled = !Store.features.spellfix;
      spellfix.checked = Store.features.spellfix && defaults.ai_spellfix_before_burn === true;
    }
    const spellfixLabel = $('#spellfix-toggle');
    if (spellfixLabel) spellfixLabel.classList.toggle('hidden', !Store.features.spellfix);
    const model = $('#opt-model')?.value || 'pathumma';
    $$('input[name="opt-model-radio"]').forEach((radio) => {
      const unavailable = installedModels.length > 0 && !installedModels.includes(radio.value);
      radio.disabled = unavailable;
      radio.closest('.model-card')?.classList.toggle('model-unavailable', unavailable);
      radio.closest('.model-card')?.setAttribute(
        'title',
        unavailable ? 'This model is not installed on this server.' : '',
      );
      radio.checked = radio.value === model;
    });
    $$('#opt-model option').forEach((option) => {
      option.disabled = installedModels.length > 0 && !installedModels.includes(option.value);
    });
  },
  handleFile(file) {
    if (file.size > Store.features.maxUploadBytes) {
      toast(`"${file.name}" is too large (max ${fmt.bytes(Store.features.maxUploadBytes)})`, 'error');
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
  },
  removeFromQueue(idx) {
    const item = NewJobPage.queue[idx];
    if (item && (item.status === 'uploading' || item.status === 'creating')) {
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
      return;
    }
    list.innerHTML = NewJobPage.queue.map((q, i) => {
      const statusBadge = q.status === 'pending' ? '<span class="badge badge-pending">Ready</span>'
        : q.status === 'uploading' ? '<span class="badge badge-running">Uploading</span>'
        : q.status === 'creating' ? '<span class="badge badge-running">Creating job</span>'
        : q.status === 'done' ? '<span class="badge badge-done">Queued</span>'
        : q.status === 'error' ? '<span class="badge badge-error">Error</span>'
        : '<span class="badge">?</span>';
      return `
        <div class="upload-queue-row" data-i="${i}">
          <div class="upload-queue-name" title="${escapeHtml(q.filename)}">${escapeHtml(q.filename)} · ${fmt.bytes(q.size)}</div>
          <div class="upload-queue-bar"><div style="width:${q.pct}%;"></div></div>
          <div class="upload-queue-pct">${statusBadge} ${q.pct}%</div>
          <button class="upload-queue-remove" data-i="${i}" type="button" title="Remove" aria-label="Remove ${escapeHtml(q.filename)}">×</button>
        </div>
      `;
    }).join('');
    list.querySelectorAll('.upload-queue-remove').forEach((b) => {
      b.addEventListener('click', (e) => {
        e.stopPropagation();
        NewJobPage.removeFromQueue(parseInt(b.dataset.i));
      });
    });
  },
  async startUpload(idx) {
    const item = NewJobPage.queue[idx];
    if (!item || item.status === 'uploading' || item.status === 'done') return;
    item.status = 'uploading';
    item.pct = 0;
    NewJobPage.renderQueue();
    try {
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
        const chunkPath = `/api/uploads/${item.upload_id}/chunk?index=${i}`;
        const resp = await apiFetch(chunkPath, {
          method: 'POST',
          headers: { 'Content-Type': 'application/octet-stream' },
          body: buf,
        });
        if (!resp.ok) throw new Error(`Chunk ${i} failed: ${resp.status}`);
        sent += (end - start);
        item.pct = Math.round((sent / file.size) * 100);
        NewJobPage.renderQueue();
      }
      // complete
      const settings = NewJobPage.collectSettings();
      const complete = await api('POST', `/api/uploads/${item.upload_id}/complete`);
      item.status = 'creating';
      NewJobPage.renderQueue();
      const created = await api('POST', '/api/jobs', {
        upload_id: complete.upload_id || item.upload_id,
        settings,
      });
      item.jobId = created.job?.id || created.job_id || created.id;
      if (!item.jobId) throw new Error('Job API did not return a job id');
      item.status = 'done';
      NewJobPage.renderQueue();
      NewJobPage.refreshSubmit();
    } catch (err) {
      console.error('Upload failed:', err);
      item.status = 'error';
      item.error = err.message;
      NewJobPage.renderQueue();
      NewJobPage.refreshSubmit();
      toast(`Upload failed: ${err.message}`, 'error');
    }
  },
  collectSettings() {
    return {
      subtitle_template_id: Store.selectedTemplate,
      model_name: $('#opt-model').value,
      language: $('#opt-language').value,
      position: $('#opt-position').value,
      max_words_per_line: parseInt($('#opt-words').value, 10) || 4,
      font_color: $('#opt-font-color').value,
      ai_spellfix_before_burn: Store.features.spellfix && $('#opt-spellfix').checked,
    };
  },
  refreshSubmit() {
    const hasFiles = NewJobPage.queue.length > 0;
    const busy = NewJobPage.queue.some((q) => q.status === 'uploading' || q.status === 'creating');
    const hasPending = NewJobPage.queue.some((q) => q.status === 'pending');
    const firstNext = $('.wizard-next[data-from="1"]');
    if (firstNext) firstNext.disabled = !hasFiles;
    const hint = $('#wizard-hint-1');
    if (hint) hint.textContent = hasFiles
      ? `${NewJobPage.queue.length} file${NewJobPage.queue.length === 1 ? '' : 's'} ready — settings can still be changed`
      : 'Add a video to continue';
    $('#btn-submit-job').disabled = !hasPending || busy || NewJobPage.preflight.hasError;
    if (hasFiles) Wizard.unlockStep(2);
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
    grid.innerHTML = '<div class="ai-suggest-loading">⏳ Generating style suggestions…</div>';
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
    source.textContent = r.source === 'ai' ? '✨ AI-powered (M3)' : '🧠 Smart fallback';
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
        $$('.template-card').forEach((c) => {
          const selected = c.dataset.id === tid;
          c.classList.toggle('selected', selected);
          c.querySelector('.template-select')?.setAttribute('aria-checked', String(selected));
        });
        // Highlight this card briefly
        grid.querySelectorAll('.ai-suggest-card').forEach((c) => c.classList.remove('applied'));
        btn.closest('.ai-suggest-card')?.classList.add('applied');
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
    // Re-evaluate all queue and preflight gates together.
    const submitBtn = $('#btn-submit-job');
    if (NewJobPage.preflight.hasError) {
      submitBtn.title = 'Resolve errors above before starting';
    } else {
      submitBtn.title = '';
    }
    NewJobPage.refreshSubmit();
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
    // Upload serially (server worker is single-threaded anyway)
    for (const { i } of pending) {
      await NewJobPage.startUpload(i);
    }
    const done = NewJobPage.queue.filter((q) => q.status === 'done' && q.jobId);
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
    for (const t of Store.templates) {
      const card = document.createElement('div');
      card.className = `template-card ${t.id === Store.selectedTemplate ? 'selected' : ''}`;
      card.dataset.id = t.id;
      card.innerHTML = `
        <button class="template-select" type="button" role="radio" aria-checked="${String(t.id === Store.selectedTemplate)}" aria-label="Select ${escapeHtml(t.name)}">
          <span class="template-sample sample-${escapeHtml(t.sample_class)}">Aa</span>
          <span class="template-name">${escapeHtml(t.name)}</span>
          <span class="template-id">${escapeHtml(t.id)}</span>
        </button>
        <button class="btn btn-ghost btn-tiny btn-preview-tpl" data-id="${escapeHtml(t.id)}" type="button" title="Watch 5-second preview" data-i18n-title="newjob.preview">▶ Preview</button>
      `;
      card.title = t.description;
      const selectTemplate = () => {
        Store.selectedTemplate = t.id;
        $$('.template-card', grid).forEach((c) => {
          const selected = c.dataset.id === t.id;
          c.classList.toggle('selected', selected);
          c.querySelector('.template-select')?.setAttribute('aria-checked', String(selected));
        });
        NewJobPage.refreshSubmit();
      };
      card.querySelector('.template-select')?.addEventListener('click', selectTemplate);
      // Preview button — open modal
      const previewBtn = card.querySelector('.btn-preview-tpl');
      if (previewBtn) {
        previewBtn.addEventListener('click', (ev) => {
          ev.stopPropagation();
          openTemplatePreview(t.id, t.name);
        });
      }
      grid.appendChild(card);
    }
    applyTranslations(grid);
  },
};

// ---------------------------------------------------------------------------
// 9. JOBS LIST PAGE
// ---------------------------------------------------------------------------
const JobsList = {
  async refresh() {
    const list = $('#jobs-list');
    list.innerHTML = '<div class="empty-state">Loading…</div>';
    try {
      const data = await api('GET', '/api/jobs?limit=100');
      if (!data.jobs.length) {
        list.innerHTML = '<div class="empty-state">No jobs yet. <a href="#/new">Create your first one →</a></div>';
        return;
      }
      list.innerHTML = '';
      for (const j of data.jobs) {
        list.appendChild(JobsList.rowEl(j));
      }
    } catch (err) {
      list.innerHTML = `<div class="empty-state">Failed to load jobs: ${escapeHtml(err.message)}</div>`;
    }
  },
  rowEl(j) {
    const row = document.createElement('div');
    row.className = 'job-row';
    row.tabIndex = 0;
    row.setAttribute('role', 'link');
    row.setAttribute('aria-label', `Open job ${j.input_filename || j.id}`);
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
    row.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        location.hash = `#/jobs/${j.id}`;
      }
    });
    return row;
  },
};

// ---------------------------------------------------------------------------
// 10. JOB DETAIL PAGE
// ---------------------------------------------------------------------------
const JobDetail = {
  currentJobId: null,
  pollTimer: null,
  pollBusy: false,
  compareUrls: [],
  compareKey: '',
  compareLoadVersion: 0,
  outputUrl: '',
  outputKey: '',
  outputLoadVersion: 0,
  resetVideo(video) {
    if (!video) return;
    try { video.pause(); } catch {}
    video.removeAttribute('src');
    try { video.load(); } catch {}
  },
  revokeUrls(urls) {
    for (const url of urls || []) {
      if (!url) continue;
      try { URL.revokeObjectURL(url); } catch {}
    }
  },
  clearCompare() {
    JobDetail.compareLoadVersion += 1;
    const urls = JobDetail.compareUrls.slice();
    JobDetail.resetVideo($('#jd-compare-before'));
    JobDetail.resetVideo($('#jd-compare-after'));
    JobDetail.compareUrls = [];
    JobDetail.compareKey = '';
    JobDetail.comparePlaying = false;
    JobDetail.revokeUrls(urls);
    const playBtn = $('#jd-compare-play');
    if (playBtn) playBtn.textContent = '▶ Play Both';
    const panel = $('#jd-compare-panel');
    if (panel) panel.style.display = 'none';
  },
  clearOutput() {
    JobDetail.outputLoadVersion += 1;
    const url = JobDetail.outputUrl;
    const video = $('#jd-output-video');
    JobDetail.resetVideo(video);
    if (video) video.classList.add('hidden');
    JobDetail.outputUrl = '';
    JobDetail.outputKey = '';
    JobDetail.revokeUrls(url ? [url] : []);
    const panel = $('#jd-output-panel');
    if (panel) {
      panel.classList.add('hidden');
      panel.setAttribute('aria-busy', 'false');
    }
    const status = $('#jd-output-status');
    if (status) {
      status.textContent = '';
      status.classList.remove('is-error');
    }
    const hint = $('#jd-output-hint');
    if (hint) {
      hint.textContent = 'Loading normalized video…';
      hint.classList.remove('is-error');
    }
  },
  releaseMedia() {
    JobDetail.clearCompare();
    JobDetail.clearOutput();
  },
  setProgress(pct, message) {
    const value = Math.max(0, Math.min(100, Number(pct) || 0));
    const bar = $('#jd-bar');
    const progress = $('#jd-progressbar');
    const msg = $('#jd-msg');
    if (bar) bar.style.width = `${value}%`;
    if (progress) progress.setAttribute('aria-valuenow', String(value));
    if (msg && message !== undefined) msg.textContent = message || '';
  },
  async open(jobId) {
    JobDetail.stopPolling();
    JobDetail.releaseMedia();
    JobDetail.currentJobId = jobId;
    $('#jd-id').textContent = jobId.slice(0, 12);
    const initial = await JobDetail.refresh();
    if (initial && JobDetail._statusLive) JobDetail.startPolling(jobId);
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
    JobDetail.setProgress(j.progress_pct, j.progress_msg || (j.error ? `❌ ${j.error}` : ''));
    JobDetail._statusLive = ['pending', 'running'].includes(j.status);
    // Update button visibility too (real-time)
    if (typeof j.output_paths !== 'undefined') {
      $('#jd-download').classList.toggle('hidden', j.status !== 'done' || !j.output_paths?.length);
    }
    $('#jd-cancel').classList.toggle('hidden', !['pending', 'running'].includes(j.status));
    $('#jd-retry').classList.toggle('hidden', j.status !== 'error');
  },
  markConnection(state) {
    const el = $('#jd-conn');
    if (!el) return;
    el.classList.remove('conn-live', 'conn-polling', 'conn-idle');
    el.classList.add(`conn-${state}`);
    el.textContent = state === 'live' ? 'Live' : state === 'polling' ? 'Polling' : 'Idle';
    el.title = state === 'live' ? 'Live updates active'
      : state === 'polling' ? 'Authenticated status polling active'
      : 'No live updates';
  },
  stopPolling() {
    if (JobDetail.pollTimer) clearInterval(JobDetail.pollTimer);
    JobDetail.pollTimer = null;
    JobDetail.pollBusy = false;
  },
  startPolling(jobId) {
    JobDetail.stopPolling();
    JobDetail.markConnection('polling');
    const poll = async () => {
      if (JobDetail.pollBusy || JobDetail.currentJobId !== jobId) return;
      JobDetail.pollBusy = true;
      try {
        const job = await api('GET', `/api/jobs/${jobId}`);
        JobDetail.applyStatus(job);
        if (!JobDetail._statusLive) {
          JobDetail.stopPolling();
          JobDetail.markConnection('idle');
          if (job.status === 'done') toast('Job complete!', 'success');
          else if (job.status === 'error') toast(`Job failed: ${job.error || ''}`, 'error');
          await JobDetail.refresh();
        }
      } catch (error) {
        console.warn('Job polling failed:', error);
      } finally {
        JobDetail.pollBusy = false;
      }
    };
    JobDetail.pollTimer = setInterval(poll, 3000);
  },
  async refresh() {
    const id = JobDetail.currentJobId;
    if (!id) return;
    try {
      const j = await api('GET', `/api/jobs/${id}`);
      JobDetail.applyStatus(j);
      // Actions
      $('#jd-download').classList.toggle('hidden', j.status !== 'done' || !j.output_paths?.length);
      $('#jd-cancel').classList.toggle('hidden', !['pending', 'running'].includes(j.status));
      $('#jd-retry').classList.toggle('hidden', j.status !== 'error');
      $('#jd-delete').classList.toggle('hidden', false);
      // Cues panel + re-burn (only for done subtitle jobs)
      const isDone = j.status === 'done' && (j.mode === 'autosu_only' || j.mode === 'autosu');
      await JobDetail.loadCues(isDone);
      await JobDetail.loadTemplates(isDone);
      // Compare before/after (only for done subtitle jobs). Await the private
      // response bodies so their Blob URLs cannot be replaced mid-stream.
      await JobDetail.loadCompare(j);
      if (JobDetail.currentJobId !== id) return null;
      // Events
      const ev = await api('GET', `/api/jobs/${id}/events?limit=300`);
      if (JobDetail.currentJobId !== id) return null;
      const box = $('#jd-events');
      box.innerHTML = '';
      for (const e of ev.events) JobDetail.appendEvent(e);
      // Normalize jobs expose their finished MP4 through an authenticated
      // endpoint, so load it as a Blob only after the lightweight detail data.
      await JobDetail.loadOutput(j);
      return j;
    } catch (err) {
      toast(`Failed to load job: ${err.message}`, 'error');
      return null;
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
    const list = $('#jd-cues-list');
    if (!list) return;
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
    const sel = $('#jd-reburn-template');
    if (!row || !sel) return;
    if (!show) {
      row.style.display = 'none';
      return;
    }
    // Load template list once and cache it on the select
    if (!sel.options || sel.options.length === 0) {
      try {
        const r = await api('GET', '/api/autosu/templates');
        const list = (r && r.templates) || [];
        sel.innerHTML = list
          .map((t) => `<option value="${escapeHtml(t.id)}">${escapeHtml(t.name)}</option>`)
          .join('');
      } catch (e) {
        // Silent — re-burn simply won't be selectable; user already sees error toast elsewhere
        return;
      }
    }
    row.style.display = '';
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
      const r = await apiFetch(a.href);
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const blob = await r.blob();
      triggerDownload(blob, `${JobDetail.currentJobId.slice(0, 8)}.srt`);
    } catch (e) { toast('SRT download failed: ' + e.message, 'error'); }
  },
  async downloadVtt() {
    const a = document.createElement('a');
    a.href = `${API}/api/jobs/${JobDetail.currentJobId}/export.vtt`;
    try {
      const r = await apiFetch(a.href);
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const blob = await r.blob();
      triggerDownload(blob, `${JobDetail.currentJobId.slice(0, 8)}.vtt`);
    } catch (e) { toast('VTT download failed: ' + e.message, 'error'); }
  },
  compareLayout: 'side',
  comparePlaying: false,
  compareBinding: false,
  async loadOutput(j) {
    const panel = $('#jd-output-panel');
    const video = $('#jd-output-video');
    const status = $('#jd-output-status');
    const hint = $('#jd-output-hint');
    if (!panel || !video) return;

    const isNormalizeDone = j.status === 'done'
      && (j.mode === 'normalize_only' || j.mode === 'normalize');
    const outputName = isNormalizeDone && Array.isArray(j.output_paths)
      ? j.output_paths.find((path) => /\.mp4$/i.test(String(path)))?.split(/[\\/]/).pop()
      : '';
    if (!isNormalizeDone || !outputName) {
      JobDetail.clearOutput();
      return;
    }

    const outputKey = `${j.id}:${outputName}`;
    if (JobDetail.outputKey === outputKey && JobDetail.outputUrl) {
      panel.classList.remove('hidden');
      return;
    }

    JobDetail.clearOutput();
    const loadVersion = ++JobDetail.outputLoadVersion;
    panel.classList.remove('hidden');
    panel.setAttribute('aria-busy', 'true');
    if (status) status.textContent = 'Loading…';
    if (hint) hint.textContent = 'Loading the authenticated normalized MP4…';

    try {
      const response = await apiFetch(`/api/jobs/${j.id}/output/${encodeURIComponent(outputName)}`);
      if (!response.ok) throw new Error(`Output video failed: HTTP ${response.status}`);
      const blob = await response.blob();
      if (!blob.size) throw new Error('Output video is empty');
      if (loadVersion !== JobDetail.outputLoadVersion || JobDetail.currentJobId !== j.id) return;

      const nextUrl = URL.createObjectURL(blob);
      if (loadVersion !== JobDetail.outputLoadVersion || JobDetail.currentJobId !== j.id) {
        JobDetail.revokeUrls([nextUrl]);
        return;
      }

      JobDetail.outputUrl = nextUrl;
      JobDetail.outputKey = outputKey;
      video.src = nextUrl;
      video.classList.remove('hidden');
      video.load();
      panel.setAttribute('aria-busy', 'false');
      if (status) status.textContent = `Ready · ${fmt.bytes(blob.size)}`;
      if (hint) hint.textContent = 'Authenticated normalized output ready to play.';
    } catch (error) {
      if (loadVersion !== JobDetail.outputLoadVersion || JobDetail.currentJobId !== j.id) return;
      JobDetail.clearOutput();
      panel.classList.remove('hidden');
      panel.setAttribute('aria-busy', 'false');
      if (status) {
        status.textContent = 'Unavailable';
        status.classList.add('is-error');
      }
      if (hint) {
        hint.textContent = 'Preview unavailable. Use Download to retrieve the output.';
        hint.classList.add('is-error');
      }
      console.warn('Normalized output preview unavailable:', error);
    }
  },
  async loadCompare(j) {
    const panel = $('#jd-compare-panel');
    if (!panel) return;
    // Need: job is done + has at least one .mp4 output.
    const isSubtitleDone = j.status === 'done'
      && (j.mode === 'autosu_only' || j.mode === 'autosu')
      && Array.isArray(j.output_paths) && j.output_paths.length > 0;
    if (!isSubtitleDone) {
      JobDetail.clearCompare();
      return;
    }
    // Find the first .mp4 in output_paths
    const outMp4 = j.output_paths.find((p) => /\.mp4$/i.test(p));
    if (!outMp4) {
      JobDetail.clearCompare();
      return;
    }
    panel.style.display = '';
    // Load both private videos as authenticated object URLs.
    const before = document.getElementById('jd-compare-before');
    const after = document.getElementById('jd-compare-after');
    if (!before || !after) return;
    const outputName = outMp4.split(/[\\/]/).pop();
    const compareKey = `${j.id}:${outputName}`;
    if (JobDetail.compareKey !== compareKey) {
      const loadVersion = ++JobDetail.compareLoadVersion;
      try {
        const [inputResp, outputResp] = await Promise.all([
          apiFetch(`/api/jobs/${j.id}/input`),
          apiFetch(`/api/jobs/${j.id}/output/${encodeURIComponent(outputName)}`),
        ]);
        if (!inputResp.ok) throw new Error(`Input video failed: HTTP ${inputResp.status}`);
        if (!outputResp.ok) throw new Error(`Output video failed: HTTP ${outputResp.status}`);
        const [inputBlob, outputBlob] = await Promise.all([
          inputResp.blob(),
          outputResp.blob(),
        ]);
        if (loadVersion !== JobDetail.compareLoadVersion || JobDetail.currentJobId !== j.id) return;

        const nextUrls = [];
        try {
          nextUrls.push(URL.createObjectURL(inputBlob));
          nextUrls.push(URL.createObjectURL(outputBlob));
        } catch (error) {
          JobDetail.revokeUrls(nextUrls);
          throw error;
        }
        if (loadVersion !== JobDetail.compareLoadVersion || JobDetail.currentJobId !== j.id) {
          JobDetail.revokeUrls(nextUrls);
          return;
        }

        const previousUrls = JobDetail.compareUrls.slice();
        try { before.pause(); } catch {}
        try { after.pause(); } catch {}
        before.removeAttribute('src');
        after.removeAttribute('src');
        JobDetail.compareUrls = nextUrls;
        before.src = nextUrls[0];
        after.src = nextUrls[1];
        before.load();
        after.load();
        JobDetail.compareKey = compareKey;
        JobDetail.revokeUrls(previousUrls);
      } catch (error) {
        if (loadVersion !== JobDetail.compareLoadVersion || JobDetail.currentJobId !== j.id) return;
        JobDetail.clearCompare();
        console.warn('Compare videos unavailable:', error);
        return;
      }
    }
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
      JobDetail.stopPolling();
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
      const newId = r.job?.id || r.job_id || r.id;
      if (!newId) throw new Error('Re-run API did not return a job id');
      location.hash = `#/jobs/${newId}`;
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
    a.href = `${API}/api/jobs/${id}/download`;
    // Browsers don't add Authorization header for downloads via <a>, so we
    // need to fetch and save as Blob.
    try {
      const resp = await apiFetch(a.href);
      if (!resp.ok) throw new Error(`Download failed: ${resp.status}`);
      const blob = await resp.blob();
      const filename = parseFilename(resp) || `autosu-${id.slice(0, 8)}.mp4`;
      triggerDownload(blob, filename);
      toast('Download started', 'success');
    } catch (err) {
      toast(`Download failed: ${err.message}`, 'error');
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
  renderAutosu(s = {}) {
    const wrap = $('#settings-autosu');
    const saveButton = $('#btn-save-autosu');
    const isAdmin = Store.user?.role === 'admin';
    saveButton?.classList.toggle('hidden', !isAdmin);
    if (saveButton) saveButton.disabled = !isAdmin;
    if (!isAdmin) {
      wrap.innerHTML = `
        <p class="managed-note">These defaults are managed by an administrator and are read-only for your account.</p>
        <dl class="managed-defaults">
          <div><dt>Template</dt><dd>${escapeHtml(s.subtitle_template_id || 'default')}</dd></div>
          <div><dt>Model</dt><dd>${escapeHtml(s.model_name || 'large')}</dd></div>
          <div><dt>Language</dt><dd>${escapeHtml(s.language || 'th')}</dd></div>
          <div><dt>Position</dt><dd>${escapeHtml(s.position || 'bottom')}</dd></div>
          <div><dt>Font size</dt><dd>${Number(s.font_size ?? 42)}</dd></div>
          <div><dt>Max words/line</dt><dd>${Number(s.max_words_per_line ?? 3)}</dd></div>
          <div><dt>AI spellfix</dt><dd>${Store.features.spellfix && s.ai_spellfix_before_burn ? 'Enabled' : 'Disabled'}</dd></div>
        </dl>
      `;
      return;
    }
    wrap.innerHTML = `
      <div class="advanced-grid">
        <label><span>Engine enabled</span>
          <input id="set-enabled" type="checkbox" ${s.enabled !== false ? 'checked' : ''} />
        </label>
        <label><span>Default template</span>
          <select id="set-template">${Store.templates.map((t) =>
            `<option value="${t.id}" ${t.id === s.subtitle_template_id ? 'selected' : ''}>${escapeHtml(t.name)}</option>`
          ).join('')}</select>
        </label>
        <label><span>Default model</span>
          <select id="set-model">
            ${['tiny', 'base', 'small', 'medium', 'pathumma', 'large'].map((m) =>
              `<option value="${m}" ${m === s.model_name ? 'selected' : ''}>${m}</option>`).join('')}
          </select>
        </label>
        <label><span>Default language</span>
          <input id="set-language" type="text" value="${escapeHtml(s.language || 'th')}" maxlength="10" />
        </label>
        <label><span>Subtitle position</span>
          <select id="set-position">
            ${['top', 'middle', 'bottom'].map((value) =>
              `<option value="${value}" ${value === s.position ? 'selected' : ''}>${value}</option>`).join('')}
          </select>
        </label>
        <label><span>Vertical position (%)</span>
          <input id="set-position-percent" type="number" min="0" max="100" value="${Number(s.position_percent ?? 88)}" />
        </label>
        <label><span>Default font size</span>
          <input id="set-font-size" type="number" min="8" max="320" value="${Number(s.font_size ?? 42)}" />
        </label>
        <label><span>Font color</span>
          <input id="set-font-color" type="color" value="${escapeHtml(s.font_color || '#FFFFFF')}" />
        </label>
        <label><span>Border color</span>
          <input id="set-border-color" type="color" value="${escapeHtml(s.border_color || '#000000')}" />
        </label>
        <label><span>Background color</span>
          <input id="set-background-color" type="color" value="${escapeHtml(s.background_color || '#000000')}" />
        </label>
        <label><span>Background opacity (%)</span>
          <input id="set-background-opacity" type="number" min="0" max="100" value="${Number(s.background_opacity ?? 20)}" />
        </label>
        <label><span>Max words per line</span>
          <input id="set-max-words" type="number" min="1" max="40" value="${Number(s.max_words_per_line ?? 3)}" />
        </label>
        <label><span>Max syllables per line</span>
          <input id="set-max-syllables" type="number" min="1" max="40" value="${Number(s.max_syllables_per_line ?? 1)}" />
        </label>
        <label><span>AI spellfix</span>
          <input id="set-spellfix" type="checkbox" ${Store.features.spellfix && s.ai_spellfix_before_burn ? 'checked' : ''} ${Store.features.spellfix ? '' : 'disabled'} />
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
    if (Store.user?.role !== 'admin') {
      toast('Subtitle defaults are managed by an administrator.', 'info');
      return;
    }
    const payload = {
      enabled: $('#set-enabled').checked,
      subtitle_template_id: $('#set-template').value,
      model_name: $('#set-model').value,
      language: $('#set-language').value.trim() || 'auto',
      position: $('#set-position').value,
      position_percent: parseInt($('#set-position-percent').value, 10),
      font_size: parseInt($('#set-font-size').value, 10) || 42,
      font_color: $('#set-font-color').value,
      border_color: $('#set-border-color').value,
      background_color: $('#set-background-color').value,
      background_opacity: parseInt($('#set-background-opacity').value, 10),
      max_words_per_line: parseInt($('#set-max-words').value, 10) || 3,
      max_syllables_per_line: parseInt($('#set-max-syllables').value, 10) || 1,
      ai_spellfix_before_burn: Store.features.spellfix && $('#set-spellfix').checked,
      speech_check_before_burn: $('#set-speech-check').checked,
    };
    try {
      const saved = await api('PUT', '/api/autosu/settings', payload);
      Store.defaults = saved;
      Store.selectedTemplate = saved.subtitle_template_id || Store.selectedTemplate;
      NewJobPage.applyDefaults(saved);
      NewJobPage.renderTemplates();
      toast('Subtitle defaults saved', 'success');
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
    table.innerHTML = '<p class="form-hint" style="text-align:center; padding:1rem;">Loading…</p>';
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
        <div class="hist-row" data-id="${j.id}" role="group" tabindex="0" aria-label="Job ${escapeHtml(file)}. Press Enter to open.">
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
      r.addEventListener('keydown', (event) => {
        if (event.target !== r) return;
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          location.hash = `#/jobs/${r.dataset.id}`;
        }
      });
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
    // Use fetch + blob to send the Authorization header (browser downloads otherwise
    // hit CORS / cookie issues for cross-origin static HTML).
    apiFetch(url)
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
        $('#dash-template-card').innerHTML = '<p class="form-hint" style="text-align:center; padding:1rem;">Run a job to discover your favorite template.</p>';
      }
    } catch (e) {
      toast('Failed to load stats: ' + e.message, 'error');
    }
    // Recent activity
    try {
      const r = await api('GET', '/api/dashboard/recent?limit=8');
      const list = $('#dash-recent');
      if (!r.jobs || !r.jobs.length) {
        list.innerHTML = '<p class="form-hint" style="text-align:center; padding:1rem;">No jobs yet. <a href="#/new">Create your first one →</a></p>';
      } else {
        list.innerHTML = r.jobs.map((j) => `
          <div class="dash-recent-row" data-id="${escapeHtml(j.id)}" role="link" tabindex="0" aria-label="Open job ${escapeHtml(j.filename || j.id)}">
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
          row.addEventListener('keydown', (event) => {
            if (event.key === 'Enter' || event.key === ' ') {
              event.preventDefault();
              location.hash = `#/jobs/${row.dataset.id}`;
            }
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
  uploadId: null,
  filename: null,
  size: 0,
  probe: null,
  previewUrl: null,

  refresh() {
    const saveBtn = $('#norm-save-defaults');
    if (saveBtn) {
      const canManageDefaults = Store.user?.role === 'admin';
      saveBtn.classList.toggle('hidden', !canManageDefaults);
      saveBtn.disabled = !canManageDefaults;
    }
    NormalizePage.loadDefaults();
    NormalizePage.wireEvents();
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
      $('#norm-preset').value = s.video_preset || 'fast';
      $('#norm-lufs').value = s.audio_lufs == null ? '' : String(s.audio_lufs);
      $('#norm-sample-rate').value = s.audio_sample_rate || '';
      $('#norm-channels').value = s.audio_channels || '';
      $('#norm-audio-bitrate').value = s.audio_bitrate || '192k';
      $('#norm-auto-color').checked = !!s.auto_color;
      $('#norm-brightness').value = s.brightness ?? 0;
      $('#norm-contrast').value = s.contrast ?? 1;
      $('#norm-saturation').value = s.saturation ?? 1;
      $('#norm-trim-start').value = s.trim_start_sec ?? 0;
      $('#norm-trim-end').value = s.trim_end_sec ?? '';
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
      dz.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          e.preventDefault();
          fi.click();
        }
      });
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
  },

  buildSettings() {
    return {
      target_resolution: $('#norm-resolution').value || null,
      target_fps: $('#norm-fps').value ? Number($('#norm-fps').value) : null,
      target_aspect: $('#norm-aspect').value || null,
      video_codec: $('#norm-codec').value || 'libx264',
      video_crf: Number($('#norm-crf').value || 18),
      video_preset: $('#norm-preset').value || 'fast',
      audio_lufs: $('#norm-lufs').value ? Number($('#norm-lufs').value) : null,
      audio_sample_rate: $('#norm-sample-rate').value ? Number($('#norm-sample-rate').value) : null,
      audio_channels: $('#norm-channels').value ? Number($('#norm-channels').value) : null,
      audio_bitrate: $('#norm-audio-bitrate').value || '192k',
      auto_color: $('#norm-auto-color').checked,
      brightness: Number($('#norm-brightness').value || 0),
      contrast: Number($('#norm-contrast').value || 1),
      saturation: Number($('#norm-saturation').value || 1),
      trim_start_sec: Number($('#norm-trim-start').value || 0),
      trim_end_sec: $('#norm-trim-end').value ? Number($('#norm-trim-end').value) : null,
    };
  },

  async handleFile(file) {
    if (!file || file.size <= 0) {
      toast('Choose a non-empty video file', 'error');
      return;
    }
    if (file.size > Store.features.maxUploadBytes) {
      toast(`Video is too large (max ${fmt.bytes(Store.features.maxUploadBytes)})`, 'error');
      return;
    }
    NormalizePage.uploadId = null;
    $('#norm-preview').disabled = true;
    $('#norm-run').disabled = true;
    if (NormalizePage.previewUrl) {
      URL.revokeObjectURL(NormalizePage.previewUrl);
      NormalizePage.previewUrl = null;
    }
    NormalizePage.filename = file.name;
    NormalizePage.size = file.size;
    $('#norm-upload-progress').classList.remove('hidden');
    $('#norm-upload-filename').textContent = file.name;
    $('#norm-upload-pct').textContent = '0%';
    $('#norm-upload-bar').style.width = '0%';
    $('#norm-upload-bar').parentElement?.setAttribute('aria-valuenow', '0');
    $('#norm-probe').classList.add('hidden');
    $('#norm-result').classList.add('hidden');
    try {
      // Init upload
      const init = await api('POST', '/api/uploads/init', { filename: file.name, size: file.size });
      NormalizePage.uploadId = init.upload_id;
      // Upload all chunks using the server-provided chunk size.
      const bar = $('#norm-upload-bar');
      const pctEl = $('#norm-upload-pct');
      const chunkSize = Number(init.chunk_size) || file.size;
      const total = Math.ceil(file.size / chunkSize);
      for (let index = 0; index < total; index += 1) {
        const start = index * chunkSize;
        const end = Math.min(start + chunkSize, file.size);
        const chunkPath = `/api/uploads/${init.upload_id}/chunk?index=${index}`;
        const resp = await apiFetch(chunkPath, {
          method: 'POST',
          headers: { 'Content-Type': 'application/octet-stream' },
          body: file.slice(start, end),
        });
        if (!resp.ok) throw new Error(`upload chunk ${index + 1}/${total} failed: ${resp.status}`);
        const pct = Math.round((end / file.size) * 90);
        bar.style.width = `${pct}%`;
        pctEl.textContent = `${pct}%`;
        bar.parentElement?.setAttribute('aria-valuenow', String(pct));
      }
      // Complete without implicitly creating a subtitle job.
      const comp = await api('POST', `/api/uploads/${init.upload_id}/complete`);
      NormalizePage.uploadId = comp.upload_id || init.upload_id;
      bar.style.width = '100%'; pctEl.textContent = '100%';
      bar.parentElement?.setAttribute('aria-valuenow', '100');
      // Probe
      const probe = await api('POST', '/api/normalize/probe', { upload_id: NormalizePage.uploadId });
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
    if (!NormalizePage.uploadId) return;
    $('#norm-result').classList.remove('hidden');
    $('#norm-result').innerHTML = 'Rendering 5s preview… (ffmpeg 2-pass)';
    const previewBtn = $('#norm-preview');
    previewBtn.disabled = true;
    try {
      const response = await apiFetch('/api/normalize/preview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          upload_id: NormalizePage.uploadId,
          settings: NormalizePage.buildSettings(),
        }),
      });
      if (!response.ok) {
        let detail = `HTTP ${response.status}`;
        try {
          const errorData = await response.json();
          detail = errorData.detail || errorData.message || detail;
        } catch {}
        throw new Error(detail);
      }
      const contentType = response.headers.get('content-type') || '';
      let blob;
      let meta = {};
      if (contentType.includes('application/json')) {
        meta = await response.json();
        const previewPath = meta.preview_url || meta.url;
        if (!previewPath || String(previewPath).startsWith('file:')) {
          throw new Error('Preview API did not return a safe fetch URL');
        }
        const previewResponse = await apiFetch(previewPath);
        if (!previewResponse.ok) throw new Error(`Preview download failed: HTTP ${previewResponse.status}`);
        blob = await previewResponse.blob();
      } else {
        blob = await response.blob();
      }
      if (NormalizePage.previewUrl) URL.revokeObjectURL(NormalizePage.previewUrl);
      NormalizePage.previewUrl = URL.createObjectURL(blob);
      const size = meta.size_bytes || blob.size;
      const duration = Number(meta.duration_sec || 5);
      $('#norm-result').innerHTML = `
        <div class="form-hint">Preview ready (${fmt.bytes(size)}, ${duration.toFixed(1)}s)</div>
        <video controls playsinline style="max-width:100%; margin-top:0.5rem; border-radius:var(--radius);" src="${NormalizePage.previewUrl}"></video>
      `;
    } catch (e) {
      $('#norm-result').innerHTML = `<div class="form-hint" style="color:var(--danger);">Preview failed: ${escapeHtml(e.message)}</div>`;
    } finally {
      previewBtn.disabled = !NormalizePage.uploadId;
    }
  },

  async run() {
    if (!NormalizePage.uploadId) return;
    try {
      const r = await api('POST', '/api/normalize/run', {
        upload_id: NormalizePage.uploadId,
        settings: NormalizePage.buildSettings(),
      });
      toast(`Normalize job queued: ${r.job_id.slice(0, 8)}`, 'success');
      location.hash = `#/jobs/${r.job_id}`;
    } catch (e) {
      toast('Run failed: ' + e.message, 'error');
    }
  },

  async saveDefaults() {
    if (Store.user?.role !== 'admin') {
      toast('Normalize defaults are managed by an administrator.', 'info');
      return;
    }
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
    list.innerHTML = '<p class="form-hint" style="text-align:center; padding:1rem;">Loading…</p>';
    try {
      const tokens = await api('GET', '/api/me/tokens');
      if (!tokens || !tokens.length) {
        list.innerHTML = '<p class="form-hint" style="text-align:center; padding:1rem;">No tokens yet. Click <strong>+ New Token</strong> to create one.</p>';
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
        '# 3. Complete upload',
        `curl -X POST ${base}/api/uploads/<upload_id>/complete \\`,
        `  -H "Authorization: Bearer ${token}"`,
        '',
        '# 4. Create subtitle job with the opaque upload_id',
        `curl -X POST ${base}/api/jobs \\`,
        `  -H "Authorization: Bearer ${token}" \\`,
        `  -H "Content-Type: application/json" \\`,
        `  -d '{"upload_id":"<upload_id>","settings":{"subtitle_template_id":"yellow_pop","model_name":"tiny","language":"th","ai_spellfix_before_burn":false}}'`,
        '',
        '# 5. Poll job status',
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
        '# 3. Complete upload',
        'requests.post(f"{API}/api/uploads/{upload_id}/complete", headers=H).raise_for_status()',
        '',
        '# 4. Create subtitle job',
        'r = requests.post(f"{API}/api/jobs", headers=H, json={',
        '    "upload_id": upload_id,',
        '    "settings": {',
        '        "subtitle_template_id": "yellow_pop",',
        '        "model_name": "tiny",',
        '        "language": "th",',
        '        "ai_spellfix_before_burn": False,',
        '    },',
        '})',
        'r.raise_for_status()',
        'job_id = r.json()["job"]["id"]',
        '',
        '# 5. Poll until done',
        'import time',
        'while True:',
        '    j = requests.get(f"{API}/api/jobs/{job_id}", headers=H).json()',
        '    print(j["status"], j.get("progress_pct", 0), "%")',
        '    if j["status"] in ("done", "error"):',
        '        break',
        '    time.sleep(3)',
        '',
        'print("Download:", f"{API}/api/jobs/{job_id}/download")',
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
        '// 3. Complete upload',
        'await fetch(`${API}/api/uploads/${upload_id}/complete`, {',
        '  method: "POST",',
        '  headers: H,',
        '});',
        '',
        '// 4. Create subtitle job',
        'const jobRes = await fetch(`${API}/api/jobs`, {',
        '  method: "POST",',
        '  headers: { ...H, "Content-Type": "application/json" },',
        '  body: JSON.stringify({',
        '    upload_id,',
        '    settings: {',
        '      subtitle_template_id: "yellow_pop",',
        '      model_name: "tiny",',
        '      language: "th",',
        '      ai_spellfix_before_burn: false,',
        '    },',
        '  }),',
        '});',
        'const { job: { id: job_id } } = await jobRes.json();',
        '',
        '// 5. Poll',
        'while (true) {',
        '  const j = await (await fetch(`${API}/api/jobs/${job_id}`, { headers: H })).json();',
        '  console.log(j.status, j.progress_pct + "%");',
        '  if (j.status === "done" || j.status === "error") break;',
        '  await new Promise(r => setTimeout(r, 3000));',
        '}',
        'console.log("Download:", `${API}/api/jobs/${job_id}/download`);',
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
  document.documentElement.lang = getLang();
  await loadPublicConfig();
  setupAuthScreen();
  Router.init();
  window.addEventListener('pagehide', () => JobDetail.releaseMedia());
  NewJobPage.init();
  Wizard.init();
  // Header buttons
  $('#btn-theme').addEventListener('click', Theme.cycle);
  $('#btn-menu')?.addEventListener('click', toggleMobileMenu);
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape') closeMobileMenu();
  });
  document.addEventListener('click', (event) => {
    if (!event.target.closest('.app-header')) closeMobileMenu();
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
    showAuthScreen();
  }
}

document.addEventListener('DOMContentLoaded', main);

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
      if (next && !next.disabled) {
        const from = Number(next.dataset.from);
        Wizard.unlockStep(from + 1);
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
      const active = Number(b.dataset.step) === n;
      b.classList.toggle('active', active);
      if (active) b.setAttribute('aria-current', 'step');
      else b.removeAttribute('aria-current');
      const stepNum = Number(b.dataset.step);
      b.classList.toggle('done', stepNum < n);
    });
    // Trigger step-specific actions
    Wizard.onEnterStep(n);
  },
  onEnterStep(n) {
    if (n === 2) {
      // Style suggestions — re-trigger if not already done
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
    const spellfix = Store.features.spellfix && ($('#opt-spellfix')?.checked ?? false);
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
    <div class="modal-box tpl-preview-box" role="dialog" aria-modal="true" aria-labelledby="tpl-preview-title" tabindex="-1">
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
  modal._returnFocus = document.activeElement;
  modal.classList.remove('hidden');
  modal.querySelector('.modal-box')?.focus();
  // Use the current font color if available
  const fontColor = $('#opt-font-color')?.value || null;
  const url = new URL('/api/subtitle/preview/' + encodeURIComponent(templateId), location.origin);
  if (fontColor) url.searchParams.set('font_color', fontColor);
  apiFetch(url)
    .then(async (r) => {
      const data = await r.json();
      if (!r.ok) throw new Error(data.detail || `HTTP ${r.status}`);
      return data;
    })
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
  const v = _previewModalEl.querySelector('video');
  if (v) v.pause();
  _previewModalEl.classList.add('hidden');
  const body = _previewModalEl.querySelector('#tpl-preview-body');
  if (body) body.innerHTML = '<div class="tpl-preview-loading">Loading preview…</div>';
  if (_previewModalEl._returnFocus?.focus) _previewModalEl._returnFocus.focus();
}
