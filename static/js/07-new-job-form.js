// 8. NEW JOB PAGE
// ---------------------------------------------------------------------------
const NewJobPage = {
  queue: [],  // [{file, filename, size, status, pct, jobId, error}, ...]
  init() {
    // Dropzone
    const dz = $('#dropzone');
    const input = $('#file-input');
    dz.addEventListener('click', () => input.click());
    dz.addEventListener('dragover', (e) => { e.preventDefault(); dz.classList.add('dragover'); });
    dz.addEventListener('dragleave', () => dz.classList.remove('dragover'));
    dz.addEventListener('drop', (e) => {
      e.preventDefault(); dz.classList.remove('dragover');
      // Multi-file support: add ALL dropped files
      const files = Array.from(e.dataTransfer.files || []);
      for (const f of files) NewJobPage.handleFile(f);
    });
    input.addEventListener('change', (e) => {
      const files = Array.from(e.target.files || []);
      for (const f of files) NewJobPage.handleFile(f);
      // Reset so same file can be re-added
      e.target.value = '';
    });
    // Settings overrides
    ['opt-model', 'opt-language', 'opt-position', 'opt-words', 'opt-font-color', 'opt-spellfix'].forEach((id) => {
      $(`#${id}`).addEventListener('change', () => {
        NewJobPage.refreshSubmit();
        NewJobPage.checkPreflight();
      });
    });
    // Submit
    $('#btn-submit-job').addEventListener('click', NewJobPage.submit);
  },
  handleFile(file) {
    if (file.size > 500 * 1024 * 1024) {
      toast(`"${file.name}" is too large (max 500 MB)`, 'error');
      return;
    }
    // Avoid duplicates
    if (NewJobPage.queue.some((q) => q.filename === file.name && q.size === file.size)) {
      toast(`"${file.name}" already in queue`, 'info');
      return;
    }
    const item = {
      file, filename: file.name, size: file.size,
      status: 'pending', pct: 0, jobId: null, error: null,
    };
    NewJobPage.queue.push(item);
    NewJobPage.renderQueue();
    NewJobPage.refreshSubmit();
    NewJobPage.checkPreflight();
    NewJobPage.checkAiSuggest();
    // Auto-start upload of just-added item if it's the first (UX: drop → uploads)
    if (NewJobPage.queue.length === 1 && item.status === 'pending') {
      NewJobPage.startUpload(0);
    }
  },
  removeFromQueue(idx) {
    const item = NewJobPage.queue[idx];
    if (item && item.status === 'uploading') {
      toast('Cannot remove a file that is uploading', 'error');
      return;
    }
    NewJobPage.queue.splice(idx, 1);
    NewJobPage.renderQueue();
    NewJobPage.refreshSubmit();
  },
  renderQueue() {
    const list = $('#upload-queue');
    if (!list) return;
    if (NewJobPage.queue.length === 0) {
      list.innerHTML = '';
      this.renderBatchSummary();
      return;
    }

    // Compact grid view for 5+ files
    const useGrid = NewJobPage.queue.length >= 5;
    const containerCls = useGrid ? 'upload-queue-grid' : 'upload-queue-list';

    list.className = containerCls;
    list.innerHTML = NewJobPage.queue.map((q, i) => {
      const statusBadge = q.status === 'pending' ? '<span class="badge badge-pending">⏳</span>'
        : q.status === 'uploading' ? '<span class="badge badge-running">⬆️</span>'
        : q.status === 'processing' ? '<span class="badge badge-running">⚙️</span>'
        : q.status === 'done' ? '<span class="badge badge-done">✓</span>'
        : q.status === 'error' ? '<span class="badge badge-error">✗</span>'
        : '<span class="badge">?</span>';

      if (useGrid) {
        // Compact card for grid view
        return `
          <div class="upload-queue-card ${q.status}" data-i="${i}" title="${escapeHtml(q.filename)}">
            <div class="upload-queue-card-top">
              <span class="upload-queue-card-name">${escapeHtml(q.filename)}</span>
              <button class="upload-queue-remove" data-i="${i}" title="Remove">×</button>
            </div>
            <div class="upload-queue-bar"><div style="width:${q.pct}%;"></div></div>
            <div class="upload-queue-card-status">
              ${statusBadge} ${q.pct}%
            </div>
          </div>
        `;
      }
      // List view for < 5 files
      return `
        <div class="upload-queue-row" data-i="${i}">
          <div class="upload-queue-name" title="${escapeHtml(q.filename)}">${escapeHtml(q.filename)} · ${fmt.bytes(q.size)}</div>
          <div class="upload-queue-bar"><div style="width:${q.pct}%;"></div></div>
          <div class="upload-queue-pct">${statusBadge} ${q.pct}%</div>
          <button class="upload-queue-remove" data-i="${i}" title="Remove">×</button>
        </div>
      `;
    }).join('');
    list.querySelectorAll('.upload-queue-remove').forEach((b) => {
      b.addEventListener('click', (e) => {
        e.stopPropagation();
        NewJobPage.removeFromQueue(parseInt(b.dataset.i));
      });
    });
    // Add "Download all" button when applicable
    this.renderBatchSummary();
  },

  renderBatchSummary() {
    // Render batch summary header (always visible above queue)
    let summary = $('#batch-summary');
    const q = NewJobPage.queue;
    if (q.length === 0) {
      if (summary) summary.remove();
      return;
    }
    const done = q.filter(x => x.status === 'done' && x.job_id).length;
    const error = q.filter(x => x.status === 'error').length;
    const running = q.filter(x => x.status === 'uploading' || x.status === 'processing').length;
    const pending = q.filter(x => x.status === 'pending').length;
    const total = q.length;
    const totalSize = q.reduce((s, x) => s + (x.size || 0), 0);
    const overallPct = total ? Math.round((done / total) * 100) : 0;

    if (!summary) {
      summary = document.createElement('div');
      summary.id = 'batch-summary';
      const queue = $('#upload-queue');
      if (queue && queue.parentNode) queue.parentNode.insertBefore(summary, queue);
    }

    const downloadEnabled = done > 0;
    const allDone = done + error === total && done > 0;

    summary.innerHTML = `
      <div class="batch-summary-header">
        <div class="batch-summary-stats">
          <strong>📦 ${t('batch.title') || 'Batch'}:</strong>
          <span class="batch-stat done">✓ ${done}</span>
          ${running ? `<span class="batch-stat running">⚙️ ${running}</span>` : ''}
          ${pending ? `<span class="batch-stat pending">⏳ ${pending}</span>` : ''}
          ${error ? `<span class="batch-stat error">✗ ${error}</span>` : ''}
          <span class="batch-stat total">(${total} ${t('batch.total') || 'files'}, ${fmt.bytes(totalSize)})</span>
        </div>
        <div class="batch-summary-actions">
          ${downloadEnabled ? `<button class="btn btn-primary" id="btn-bulk-download">
            ⬇️ ${t('batch.download_all') || 'Download all'} (${done} ${fmt.bytes(0).replace('0 B', 'files')})
          </button>` : ''}
        </div>
      </div>
      <div class="batch-summary-bar"><div style="width:${overallPct}%;"></div></div>
      ${allDone ? `<div class="batch-summary-complete">🎉 ${t('batch.complete') || 'All done!'} <a href="/history">${t('batch.view_history') || 'View in history'}</a></div>` : ''}
    `;

    const dlBtn = $('#btn-bulk-download');
    if (dlBtn) {
      dlBtn.addEventListener('click', () => NewJobPage.bulkDownload());
    }
  },

  async bulkDownload() {
    // Get all job_ids that are done
    const doneJobs = NewJobPage.queue.filter(x => x.status === 'done' && x.job_id);
    if (doneJobs.length === 0) {
      toast(t('batch.no_done') || 'No completed jobs to download', 'warn');
      return;
    }
    let url;
    // Prefer batch download if we have a batch_id
    if (NewJobPage._batchId) {
      url = `/api/batches/${NewJobPage._batchId}/download`;
    } else {
      if (doneJobs.length > 50) {
        toast(t('batch.too_many') || 'Max 50 jobs per download. Please download in batches.', 'warn');
      }
      const ids = doneJobs.slice(0, 50).map(x => x.job_id).join(',');
      url = `/api/jobs/download/bulk?ids=${ids}`;
    }
    // Trigger download
    const a = document.createElement('a');
    a.href = url;
    a.target = '_blank';
    a.rel = 'noopener';
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    toast(`${doneJobs.length} ${t('batch.downloading') || 'files downloading...'}`, 'info');
  },
  async startUpload(idx) {
    const item = NewJobPage.queue[idx];
    if (!item || item.status === 'uploading' || item.status === 'done') return;
    item.status = 'uploading';
    item.pct = 0;
    NewJobPage.renderQueue();
    try {
      // If this is a batch (3+ files), create batch first (only once)
      if (!NewJobPage._batchId && NewJobPage.queue.length >= 3) {
        try {
          const settings = NewJobPage.collectSettings();
          const batch = await api('POST', '/api/batches', {
            name: `batch-${new Date().toISOString().slice(0, 16).replace('T', '-')}`,
            settings,
          });
          NewJobPage._batchId = batch.batch_id;
          item.batchId = batch.batch_id;
          console.log('Created batch:', batch.batch_id);
        } catch (e) {
          console.warn('Failed to create batch (non-fatal):', e);
        }
      }

      // init
      const init = await api('POST', '/api/uploads/init', {
        filename: item.filename,
        size: item.size,
      });
      item.upload_id = init.upload_id;
      item.chunk_size = init.chunk_size;
      // chunked upload
      const file = item.file;
      const total = Math.ceil(file.size / item.chunk_size);
      let sent = 0;
      for (let i = 0; i < total; i++) {
        const start = i * item.chunk_size;
        const end = Math.min(start + item.chunk_size, file.size);
        const blob = file.slice(start, end);
        const buf = await blob.arrayBuffer();
        const resp = await fetch(`${API}/api/uploads/${item.upload_id}/chunk?index=${i}`, {
          method: 'POST',
          headers: {
            'Authorization': `Bearer ${Store.accessToken}`,
            'Content-Type': 'application/octet-stream',
          },
          body: buf,
        });
        if (!resp.ok) throw new Error(`Chunk ${i} failed: ${resp.status}`);
        sent += (end - start);
        item.pct = Math.round((sent / file.size) * 100);
        NewJobPage.renderQueue();
      }
      // complete
      const settings = NewJobPage.collectSettings();
      const complete = await api('POST', `/api/uploads/${item.upload_id}/complete`, {
        filename: item.filename,
        settings,
        batch_id: NewJobPage._batchId || '',
      });
      item.jobId = complete.job_id;
      item.status = 'done';
      NewJobPage.renderQueue();
      // Update rate-limit from response (server-authoritative)
      if (complete.rate_limit) {
        Store.rateLimit = {
