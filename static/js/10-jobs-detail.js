    `).join('');
    list.querySelectorAll('[data-action="edit-cue"]').forEach((b) => {
      b.addEventListener('click', () => JobDetail.editCue(Number(b.dataset.i)));
    });
    list.querySelectorAll('.cue-text').forEach((t) => {
      t.addEventListener('dblclick', () => JobDetail.editCue(Number(t.dataset.i)));
    });
  },
  editCue(i) {
    const c = JobDetail.cues[i];
    if (!c) return;
    const cell = list.querySelector(`.cue-text[data-i="${i}"]`);
    if (!cell) return;
    cell.innerHTML = `<textarea data-i="${i}">${escapeHtml(c.text)}</textarea>`;
    const ta = cell.querySelector('textarea');
    ta.focus();
    ta.addEventListener('input', () => {
      JobDetail.cues[i].text = ta.value;
      JobDetail.cuesDirty = true;
      $('#jd-save-cues').classList.remove('hidden');
      $('#jd-cancel-edit').classList.remove('hidden');
    });
  },
  async loadTemplates(show) {
    const row = $('#jd-reburn-row');
    if (!show) { row.style.display = 'none'; return; }
    row.style.display = '';
    if ($('#jd-reburn-template').options.length) return;
    try {
      const r = await api('GET', '/api/autosu/templates');
      const sel = $('#jd-reburn-template');
      sel.innerHTML = (r.templates || []).map((t) =>
        `<option value="${escapeHtml(t.id)}">${escapeHtml(t.name)}</option>`
      ).join('');
    } catch (e) {
      // ignore — re-burn won't work without templates
    }
  },
  async reburn() {
    const tpl = $('#jd-reburn-template').value;
    if (!tpl) return;
    try {
      const r = await api('POST', `/api/jobs/${JobDetail.currentJobId}/reburn`, { subtitle_template_id: tpl });
      toast(`Re-burn queued: ${r.job_id.slice(0, 8)}`, 'success');
      location.hash = `#/jobs/${r.job_id}`;
    } catch (e) {
      toast('Re-burn failed: ' + e.message, 'error');
    }
  },
  async saveCues() {
    try {
      await api('PUT', `/api/jobs/${JobDetail.currentJobId}/cues`, { cues: JobDetail.cues });
      JobDetail.cuesDirty = false;
      $('#jd-save-cues').classList.add('hidden');
      $('#jd-cancel-edit').classList.add('hidden');
      toast('Cues saved', 'success');
    } catch (e) {
      toast('Save failed: ' + e.message, 'error');
    }
  },
  cancelEdit() {
    if (!JobDetail.cuesDirty || confirm('Discard unsaved changes?')) {
      JobDetail.cuesDirty = false;
      $('#jd-save-cues').classList.add('hidden');
      $('#jd-cancel-edit').classList.add('hidden');
      JobDetail.renderCues();
    }
  },
  async downloadSrt() {
    const a = document.createElement('a');
    a.href = `${API}/api/jobs/${JobDetail.currentJobId}/export.srt`;
    try {
      const r = await fetch(a.href, { headers: { Authorization: `Bearer ${Store.accessToken}` } });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const blob = await r.blob();
      triggerDownload(blob, `${JobDetail.currentJobId.slice(0, 8)}.srt`);
    } catch (e) { toast('SRT download failed: ' + e.message, 'error'); }
  },
  async downloadVtt() {
    const a = document.createElement('a');
    a.href = `${API}/api/jobs/${JobDetail.currentJobId}/export.vtt`;
    try {
      const r = await fetch(a.href, { headers: { Authorization: `Bearer ${Store.accessToken}` } });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const blob = await r.blob();
      triggerDownload(blob, `${JobDetail.currentJobId.slice(0, 8)}.vtt`);
    } catch (e) { toast('VTT download failed: ' + e.message, 'error'); }
  },
  compareLayout: 'side',
  comparePlaying: false,
  compareBinding: false,
  async loadCompare(j) {
    const panel = $('#jd-compare-panel');
    if (!panel) return;
    // Need: job is done + has input_path + has at least one .mp4 output
    const isSubtitleDone = j.status === 'done'
      && (j.mode === 'autosu_only' || j.mode === 'autosu')
      && Array.isArray(j.output_paths) && j.output_paths.length > 0
      && j.input_path;
    if (!isSubtitleDone) { panel.style.display = 'none'; return; }
    // Find the first .mp4 in output_paths
    const outMp4 = j.output_paths.find((p) => /\.mp4$/i.test(p));
    if (!outMp4) { panel.style.display = 'none'; return; }
    panel.style.display = '';
    // Set src on both videos — fetch a temp download URL
    const before = document.getElementById('jd-compare-before');
    const after = document.getElementById('jd-compare-after');
    if (!before || !after) return;
    const beforeUrl = `${API}/api/jobs/${j.id}/download/${encodeURIComponent((j.input_path.split('/').pop()))}`;
    const afterUrl = `${API}/api/jobs/${j.id}/download/${encodeURIComponent(outMp4.split('/').pop())}`;
    // Avoid reloading same video when user just clicks refresh
    if (before.src !== beforeUrl) { before.src = beforeUrl; before.load(); }
    if (after.src !== afterUrl) { after.src = afterUrl; after.load(); }
    // Layout switcher
    if (!JobDetail.compareBinding) {
      JobDetail.compareBinding = true;
      $$('.cmp-layout-btn').forEach((b) => {
        b.addEventListener('click', () => {
          $$('.cmp-layout-btn').forEach((x) => x.classList.remove('active'));
          b.classList.add('active');
          JobDetail.compareLayout = b.dataset.layout;
          const view = $('#jd-compare-view');
          view.classList.remove('cmp-side', 'cmp-stack', 'cmp-diff');
          view.classList.add(`cmp-${JobDetail.compareLayout}`);
        });
      });
      // Sync play/pause
      const playBtn = $('#jd-compare-play');
      if (playBtn) {
        playBtn.addEventListener('click', () => {
          if (before.paused || after.paused) {
            // Sync to earliest loaded position
            const t = Math.min(before.currentTime || 0, after.currentTime || 0);
            before.currentTime = t; after.currentTime = t;
            const p = before.play();
            const p2 = after.play();
            if (p && p.catch) p.catch(() => {});
            if (p2 && p2.catch) p2.catch(() => {});
            playBtn.textContent = '⏸ Pause Both';
            JobDetail.comparePlaying = true;
          } else {
            before.pause(); after.pause();
            playBtn.textContent = '▶ Play Both';
            JobDetail.comparePlaying = false;
          }
        });
      }
      // Auto-pause other when one ends
      before.addEventListener('play', () => { if (after.paused) after.play().catch(() => {}); });
      after.addEventListener('play', () => { if (before.paused) before.play().catch(() => {}); });
      before.addEventListener('pause', () => { if (!after.paused) after.pause(); });
      after.addEventListener('pause', () => { if (!before.paused) before.pause(); });
      // Keep times in sync when one scrubs
      let isSyncing = false;
      const syncTime = (src, dst) => {
        if (isSyncing) return;
        if (Math.abs(src.currentTime - dst.currentTime) > 0.15) {
          isSyncing = true;
          dst.currentTime = src.currentTime;
          setTimeout(() => { isSyncing = false; }, 50);
        }
      };
      before.addEventListener('seeked', () => syncTime(before, after));
      after.addEventListener('seeked', () => syncTime(after, before));
      before.addEventListener('timeupdate', () => syncTime(before, after));
      after.addEventListener('timeupdate', () => syncTime(after, before));
    }
  },
  appendEvent(e) {
    const box = $('#jd-events');
    const div = document.createElement('div');
    div.className = `job-event ${e.level || 'info'}`;
    const ts = e.ts ? new Date(e.ts).toLocaleTimeString() : '';
    div.innerHTML = `<span class="ts">${ts}</span>${escapeHtml(e.message)}`;
    box.appendChild(div);
    box.scrollTop = box.scrollHeight;
  },
  async cancel() {
    const id = JobDetail.currentJobId;
    if (!id) return;
    if (!confirm('Cancel this job? Any partial output will be deleted.')) return;
    try {
      await api('POST', `/api/jobs/${id}/cancel`);
      toast('Cancellation requested', 'info');
      // Close WS, refresh
      if (JobDetail.ws) { try { JobDetail.ws.close(); } catch {} JobDetail.ws = null; }
      JobDetail.markConnection('idle');
      setTimeout(() => JobDetail.refresh(), 500);
    } catch (e) {
      toast('Cancel failed: ' + e.message, 'error');
    }
  },
  async rerun() {
    const id = JobDetail.currentJobId;
    if (!id) return;
    if (!confirm('Re-run this job with the same settings?')) return;
    try {
      const r = await api('POST', `/api/jobs/${id}/rerun`);
      toast('Job re-queued', 'success');
      location.hash = `#/jobs/${r.id}`;
    } catch (e) {
      toast('Re-run failed: ' + e.message, 'error');
    }
  },
  async retryFailedPhase() {
    // Smart retry: for "error" jobs, re-run only the failed phase
    // (transcribe if no SRT, burn if SRT exists). Currently aliases to rerun.
    return JobDetail.rerun();
  },
  async download() {
    const id = JobDetail.currentJobId;
    if (!id) return;
    // Use direct window navigation — browser will save file via Content-Disposition
    const a = document.createElement('a');
    a.href = `${API}/api/jobs/${id}/download?_t=${Store.accessToken.slice(-8)}`;
    // Browsers don't add Authorization header for downloads via <a>, so we
    // need to fetch and save as Blob.
    try {
      const resp = await fetch(a.href, { headers: { Authorization: `Bearer ${Store.accessToken}` } });
      if (!resp.ok) throw new Error(`Download failed: ${resp.status}`);
      const blob = await resp.blob();
      const filename = parseFilename(resp) || `autosu-${id.slice(0, 8)}.mp4`;
      triggerDownload(blob, filename);
      toast('Download started', 'success');
    } catch (err) {
      toast(`Download failed: ${err.message}`, 'error');
    }
  },
  async cancel() {
    const id = JobDetail.currentJobId;
    try {
      await api('DELETE', `/api/jobs/${id}`);
      toast('Job cancelled', 'info');
      JobDetail.refresh();
    } catch (err) {
      toast(`Cancel failed: ${err.message}`, 'error');
    }
  },
  async deleteJob() {
    const id = JobDetail.currentJobId;
    if (!confirm('Delete this job and its outputs?')) return;
    try {
      await api('DELETE', `/api/jobs/${id}`);
      toast('Job deleted', 'success');
      location.hash = '#/jobs';
    } catch (err) {
      toast(`Delete failed: ${err.message}`, 'error');
    }
  },
};

function parseFilename(resp) {
  const cd = resp.headers.get('content-disposition') || '';
  const m = cd.match(/filename="?([^"]+)"?/);
  return m ? m[1] : null;
}

function triggerDownload(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// ---------------------------------------------------------------------------
