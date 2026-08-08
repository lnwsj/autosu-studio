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
