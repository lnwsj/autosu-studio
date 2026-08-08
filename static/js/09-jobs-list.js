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
  ws: null,
  wsRetryCount: 0,
  async open(jobId) {
    JobDetail.currentJobId = jobId;
    $('#jd-id').textContent = jobId.slice(0, 12);
    JobDetail.refresh();
    // Close any existing connection
    if (JobDetail.eventSource) JobDetail.eventSource.close();
    if (JobDetail.ws) { try { JobDetail.ws.close(); } catch {} JobDetail.ws = null; }
    // Try WebSocket first (faster, lower overhead)
    const wsUrl = `${WS_URL}/ws/jobs/${jobId}?token=${encodeURIComponent(Store.accessToken || '')}`;
    try {
      JobDetail.ws = new WebSocket(wsUrl);
      JobDetail.ws.onopen = () => {
        JobDetail.wsRetryCount = 0;
        JobDetail.markConnection('live');
      };
      JobDetail.ws.onmessage = (e) => {
        try { JobDetail.handleWsMessage(JSON.parse(e.data)); } catch {}
      };
      JobDetail.ws.onerror = () => {
        // WS failed — fall back to SSE
        JobDetail.markConnection('polling');
      };
      JobDetail.ws.onclose = (ev) => {
        JobDetail.markConnection('idle');
        // If the job is still running, retry WS (or fall back to SSE)
        const jid = JobDetail.currentJobId;
        if (!jid) return;
        if (JobDetail._statusLive && JobDetail.wsRetryCount < 3 && ev && ev.code !== 1000) {
          JobDetail.wsRetryCount += 1;
          setTimeout(() => JobDetail.open(jid), 1500);
        } else {
          JobDetail.startSse(jid);
        }
      };
    } catch (err) {
      JobDetail.startSse(jobId);
    }
  },
  handleWsMessage(d) {
    if (!d || !d.type) return;
    if (d.type === 'snapshot') {
      // Initial state from server
      JobDetail.applyStatus(d.job);
    } else if (d.type === 'progress') {
      $('#jd-bar').style.width = `${d.pct}%`;
      $('#jd-msg').textContent = d.msg;
      if (d.status) {
        $('#jd-status').className = `badge badge-${d.status}`;
        $('#jd-status').textContent = d.status;
        JobDetail._statusLive = ['done', 'error', 'cancelled'].includes(d.status) ? false : true;
      }
    } else if (d.type === 'event') {
      JobDetail.appendEvent(d);
    } else if (d.type === 'done') {
      JobDetail.markConnection('idle');
      toast('Job complete!', 'success');
      JobDetail.refresh();
    } else if (d.type === 'error') {
      JobDetail.markConnection('idle');
      toast(`Job failed: ${d.message || ''}`, 'error');
      JobDetail.refresh();
    } else if (d.type === 'cancelled') {
      JobDetail.markConnection('idle');
      toast('Job cancelled', 'info');
      JobDetail.refresh();
    } else if (d.type === 'ping') {
      // keep-alive — no-op
    }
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
    $('#jd-bar').style.width = `${j.progress_pct || 0}%`;
    $('#jd-msg').textContent = j.progress_msg || (j.error ? `❌ ${j.error}` : '');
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
    el.textContent = state === 'live' ? '🟢 Live' : state === 'polling' ? '🟡 Polling' : '⚫ Idle';
    el.title = state === 'live' ? 'WebSocket connected — updates push instantly'
      : state === 'polling' ? 'SSE polling active'
      : 'No live updates';
  },
  startSse(jobId) {
    if (JobDetail.eventSource) JobDetail.eventSource.close();
    JobDetail.eventSource = new EventSource(
      `${API}/api/jobs/${jobId}/events/stream?token=${encodeURIComponent(Store.accessToken || '')}`
    );
    JobDetail.markConnection('polling');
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
      try { JobDetail.appendEvent(JSON.parse(e.data)); } catch {}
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
      $('#jd-retry').classList.toggle('hidden', j.status !== 'error');
      $('#jd-delete').classList.toggle('hidden', false);
      // Cues panel + re-burn (only for done subtitle jobs)
      const isDone = j.status === 'done' && (j.mode === 'autosu_only' || j.mode === 'autosu');
      await JobDetail.loadCues(isDone);
      await JobDetail.loadTemplates(isDone);
      // Compare before/after (only for done jobs with both input + output)
      JobDetail.loadCompare(j);
      // Events
      const ev = await api('GET', `/api/jobs/${id}/events?limit=300`);
      const box = $('#jd-events');
      box.innerHTML = '';
      for (const e of ev.events) JobDetail.appendEvent(e);
    } catch (err) {
      toast(`Failed to load job: ${err.message}`, 'error');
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
