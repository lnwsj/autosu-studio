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
