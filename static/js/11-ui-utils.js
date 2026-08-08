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
