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
