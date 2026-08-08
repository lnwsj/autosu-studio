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
