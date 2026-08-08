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
