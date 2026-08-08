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
