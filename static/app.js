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
  // Active upload tracking
  activeUpload: null,  // { upload_id, filename, size, file, xhr }
  selectedTemplate: 'yellow_pop',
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
// 3. API CLIENT (with auto-refresh)
// ---------------------------------------------------------------------------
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
        Store.accessToken = data.accessToken || null;
        Store.refreshToken = data.refreshToken || null;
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
    '#/new': 'view-new',
    '#/jobs': 'view-jobs',
    '#/jobs/': 'view-jobs',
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
      }
      const back = e.target.closest('[data-route]');
      if (back) {
        e.preventDefault();
        location.hash = `#/${back.dataset.route}`;
      }
    });
  },
  go() {
    const hash = location.hash || '#/new';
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
    if (viewId === 'view-settings') SettingsPage.refresh();
    if (viewId === 'view-developer') DeveloperPage.refresh();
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
}

// ---------------------------------------------------------------------------
// 8. NEW JOB PAGE
// ---------------------------------------------------------------------------
const NewJobPage = {
  init() {
    // Dropzone
    const dz = $('#dropzone');
    const input = $('#file-input');
    dz.addEventListener('click', () => input.click());
    dz.addEventListener('dragover', (e) => { e.preventDefault(); dz.classList.add('dragover'); });
    dz.addEventListener('dragleave', () => dz.classList.remove('dragover'));
    dz.addEventListener('drop', (e) => {
      e.preventDefault(); dz.classList.remove('dragover');
      if (e.dataTransfer.files[0]) NewJobPage.handleFile(e.dataTransfer.files[0]);
    });
    input.addEventListener('change', (e) => {
      if (e.target.files[0]) NewJobPage.handleFile(e.target.files[0]);
    });
    // Settings overrides
    ['opt-model', 'opt-language', 'opt-position', 'opt-words', 'opt-font-color', 'opt-spellfix'].forEach((id) => {
      $(`#${id}`).addEventListener('change', NewJobPage.refreshSubmit);
    });
    // Submit
    $('#btn-submit-job').addEventListener('click', NewJobPage.submit);
  },
  handleFile(file) {
    if (file.size > 500 * 1024 * 1024) {
      toast('File too large (max 500 MB)', 'error');
      return;
    }
    Store.activeUpload = { file, filename: file.name, size: file.size };
    $('#upload-filename').textContent = file.name;
    $('#upload-pct').textContent = fmt.bytes(file.size);
    $('#upload-progress').classList.remove('hidden');
    $('#upload-bar').style.width = '0%';
    NewJobPage.refreshSubmit();
    NewJobPage.startUpload();
  },
  async startUpload() {
    const u = Store.activeUpload;
    if (!u) return;
    try {
      // init
      const init = await api('POST', '/api/uploads/init', {
        filename: u.filename,
        size: u.size,
      });
      u.upload_id = init.upload_id;
      u.chunk_size = init.chunk_size;
      // chunked upload
      const file = u.file;
      const total = Math.ceil(file.size / u.chunk_size);
      let sent = 0;
      for (let i = 0; i < total; i++) {
        const start = i * u.chunk_size;
        const end = Math.min(start + u.chunk_size, file.size);
        const blob = file.slice(start, end);
        const buf = await blob.arrayBuffer();
        const resp = await fetch(`${API}/api/uploads/${u.upload_id}/chunk?index=${i}`, {
          method: 'POST',
          headers: {
            'Authorization': `Bearer ${Store.accessToken}`,
            'Content-Type': 'application/octet-stream',
          },
          body: buf,
        });
        if (!resp.ok) throw new Error(`Chunk ${i} failed: ${resp.status}`);
        sent += (end - start);
        const pct = Math.round((sent / file.size) * 100);
        $('#upload-bar').style.width = `${pct}%`;
        $('#upload-pct').textContent = `${pct}%`;
      }
      // complete
      const settings = NewJobPage.collectSettings();
      const complete = await api('POST', `/api/uploads/${u.upload_id}/complete`, {
        filename: u.filename,
        settings,
      });
      toast('Upload complete — job queued', 'success');
      location.hash = `#/jobs/${complete.job_id}`;
    } catch (err) {
      console.error('Upload failed:', err);
      toast(`Upload failed: ${err.message}`, 'error');
      $('#upload-bar').style.width = '0%';
      $('#upload-pct').textContent = 'failed';
    }
  },
  collectSettings() {
    return {
      subtitle_template_id: Store.selectedTemplate,
      model_name: $('#opt-model').value,
      language: $('#opt-language').value,
      position: $('#opt-position').value,
      max_words_per_line: parseInt($('#opt-words').value, 10) || 3,
      font_color: $('#opt-font-color').value,
      ai_spellfix_before_burn: $('#opt-spellfix').checked,
    };
  },
  refreshSubmit() {
    const ok = !!Store.activeUpload && !!Store.selectedTemplate;
    $('#btn-submit-job').disabled = !ok || !Store.activeUpload?.upload_id;
  },
  async submit() {
    // already uploaded on file drop; just navigate to job
    const jobId = Store.activeUpload?.job_id;
    if (jobId) {
      location.hash = `#/jobs/${jobId}`;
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
        <div class="template-sample sample-${t.sample_class}">Aa</div>
        <div class="template-name">${escapeHtml(t.name)}</div>
        <div class="template-id">${escapeHtml(t.id)}</div>
      `;
      card.title = t.description;
      card.addEventListener('click', () => {
        Store.selectedTemplate = t.id;
        $$('.template-card', grid).forEach((c) => c.classList.toggle('selected', c.dataset.id === t.id));
        NewJobPage.refreshSubmit();
      });
      grid.appendChild(card);
    }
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
  async open(jobId) {
    JobDetail.currentJobId = jobId;
    $('#jd-id').textContent = jobId.slice(0, 12);
    JobDetail.refresh();
    if (JobDetail.eventSource) JobDetail.eventSource.close();
    // EventSource doesn't support custom headers in browsers — pass token via query.
    JobDetail.eventSource = new EventSource(
      `${API}/api/jobs/${jobId}/events/stream?token=${encodeURIComponent(Store.accessToken || '')}`
    );
    JobDetail.eventSource.addEventListener('progress', (e) => {
      try {
        const d = JSON.parse(e.data);
        $('#jd-bar').style.width = `${d.pct}%`;
        $('#jd-msg').textContent = d.msg;
        $('#jd-status').className = `badge badge-${d.status}`;
        $('#jd-status').textContent = d.status;
      } catch {}
    });
    JobDetail.eventSource.addEventListener('event', (e) => {
      try {
        const d = JSON.parse(e.data);
        JobDetail.appendEvent(d);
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
    JobDetail.eventSource.onerror = () => {
      // browser will auto-retry; if status is done, close
    };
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
      $('#jd-delete').classList.toggle('hidden', false);
      // Events
      const ev = await api('GET', `/api/jobs/${id}/events?limit=300`);
      const box = $('#jd-events');
      box.innerHTML = '';
      for (const e of ev.events) JobDetail.appendEvent(e);
    } catch (err) {
      toast(`Failed to load job: ${err.message}`, 'error');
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
  // Header buttons
  $('#btn-theme').addEventListener('click', Theme.cycle);
  $('#btn-logout').addEventListener('click', () => Auth.logout());
  // Jobs list
  $('#btn-refresh-jobs').addEventListener('click', () => JobsList.refresh());
  // Job detail buttons
  $('#jd-download').addEventListener('click', () => JobDetail.download());
  $('#jd-cancel').addEventListener('click', () => JobDetail.cancel());
  $('#jd-delete').addEventListener('click', () => JobDetail.deleteJob());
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
  // Auth check
  Auth.load();
  if (Store.accessToken && Store.user) {
    await afterLogin();
  } else {
    showAuthScreen();
  }
}

document.addEventListener('DOMContentLoaded', main);
