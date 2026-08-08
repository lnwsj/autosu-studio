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
