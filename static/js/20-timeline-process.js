      // Update local state from server
      if (job.clips) {
        this.state.clips = job.clips.map((c, idx) => {
          return {
            id: c.id,
            clipIndex: c.clip_index,
            filename: c.filename,
            fileSize: c.file_size,
            duration: c.duration_sec,
            status: c.status,
            cues: c.cues || [],
            outputPath: c.output_path,
            error: c.error,
          };
        });
      }
      this.renderUploadGrid();
      this.renderClipsList();
      this.renderExport();
    } catch (e) {
      console.error('refreshList error:', e);
    }
  },

  renderClipsList() {
    const list = document.getElementById('tl-clips-list');
    const step = document.getElementById('tl-step-clips');
    if (!list || !step) return;
    if (this.state.clips.length === 0) {
      step.style.display = 'none';
      return;
    }
    step.style.display = 'flex';
    list.innerHTML = '';
    this.state.clips.forEach((clip, i) => {
      const div = document.createElement('div');
      div.className = 'tl-clip-card';
      const dur = clip.duration ? clip.duration.toFixed(1) + 's' : '?';
      const size = this.fmtSize(clip.fileSize);
      div.innerHTML = `
        <input type="checkbox" class="tl-clip-checkbox" data-idx="${i}" ${clip.status === 'done' ? 'checked' : ''}>
        <div class="tl-clip-info">
          <div class="tl-clip-name">🎬 ${this.escape(clip.filename)}</div>
          <div class="tl-clip-meta">${dur} · ${size} · ${clip.cues ? clip.cues.length : 0} ซับ</div>
        </div>
        <div class="tl-clip-status ${clip.status}">${this.statusLabel(clip.status)}</div>
      `;
      div.querySelector('.tl-clip-checkbox').addEventListener('change', e => {
        clip._selected = e.target.checked;
      });
      div.addEventListener('click', (e) => {
        if (e.target.tagName === 'INPUT') return;
        this.openEditor(i);
      });
      list.appendChild(div);
    });
  },

  renderExport() {
    const step = document.getElementById('tl-step-export');
    if (!step) return;
    const hasAny = this.state.clips.some(c => c.status === 'done');
    step.style.display = hasAny ? 'flex' : 'none';
  },

  statusLabel(s) {
    return {pending: 'รอ', uploaded: 'อัปโหลดแล้ว', processing: 'กำลังทำ',
            done: 'เสร็จ', error: 'ผิดพลาด'}[s] || s;
  },

  async openEditor(clipIndex) {
    const clip = this.state.clips[clipIndex];
    if (!clip) return;
    this.state.currentClip = clip;
    const modal = document.getElementById('tl-editor-modal');
    modal.style.display = 'flex';
    document.getElementById('tl-editor-title').textContent = `Edit: ${clip.filename}`;
    document.getElementById('tl-editor-meta').textContent =
      `${clip.duration ? clip.duration.toFixed(1) + 's' : '?'} · ${this.fmtSize(clip.fileSize)} · status: ${clip.status}`;
    // Set video src
    const player = document.getElementById('tl-editor-player');
    player.src = `/api/timeline/jobs/${this.state.jobId}/download/${clip.filename}?t=${Date.now()}`;
    // Set status
    const status = document.getElementById('tl-editor-subs-status');
    if (clip.status === 'done' && clip.cues && clip.cues.length > 0) {
      status.textContent = `✅ AI แก้แล้ว · ${clip.cues.length} ข้อความ`;
    } else if (clip.cues && clip.cues.length > 0) {
      status.textContent = `${clip.cues.length} ข้อความ (ยังไม่ burn)`;
    } else {
      status.textContent = '⏳ ยังไม่มีซับ';
    }
    this.renderCues(clip.cues || []);
  },

  renderCues(cues) {
    const list = document.getElementById('tl-cues-list');
    if (!list) return;
    list.innerHTML = '';
    cues.forEach((cue, i) => {
      const [start, end, text] = cue;
      const div = document.createElement('div');
      div.className = 'tl-cue-row';
      div.innerHTML = `
        <div class="tl-cue-time">${this.fmtTime(start)} → ${this.fmtTime(end)}</div>
        <input type="text" class="tl-cue-input" data-idx="${i}" value="${this.escape(text || '')}" placeholder="ข้อความ...">
        <button class="tl-cue-del" data-idx="${i}">×</button>
      `;
      div.querySelector('.tl-cue-input').addEventListener('input', e => {
        cues[i][2] = e.target.value;
      });
      div.querySelector('.tl-cue-del').addEventListener('click', () => {
        cues.splice(i, 1);
        this.renderCues(cues);
      });
      list.appendChild(div);
    });
  },

  addCue() {
    if (!this.state.currentClip) return;
    if (!this.state.currentClip.cues) this.state.currentClip.cues = [];
    const last = this.state.currentClip.cues[this.state.currentClip.cues.length - 1];
    const start = last ? last[1] : 0;
    this.state.currentClip.cues.push([start, start + 2, '']);
    this.renderCues(this.state.currentClip.cues);
  },

  async saveCues() {
    if (!this.state.currentClip || !this.state.jobId) return;
    try {
      const resp = await fetch(`/api/timeline/jobs/${this.state.jobId}/clips/${this.state.currentClip.clipIndex}/subtitles`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${this.state.token}` },
        body: JSON.stringify({ cues: this.state.currentClip.cues })
      });
      if (!resp.ok) throw new Error(await resp.text());
      this.toast('บันทึกซับแล้ว', 'success');
    } catch (e) {
      this.toast('Save failed: ' + e.message, 'error');
    }
  },

  async aiFix() {
    if (!this.state.currentClip || !this.state.jobId) return;
    this.toast('AI แก้ใหม่: ต้อง re-process คลิปนี้', 'info');
    // Trigger re-process for this clip via /process
    try {
      await fetch(`/api/timeline/jobs/${this.state.jobId}/process`, {
        method: 'POST',
        headers: { 'Authorization': `Bearer ${this.state.token}` }
      });
      this.toast('AI แก้ใหม่เริ่มแล้ว', 'info');
      this.refreshList();
    } catch (e) {
      this.toast('AI fix failed: ' + e.message, 'error');
    }
  },

  async reburn() {
    if (!this.state.currentClip || !this.state.jobId) return;
    this.toast('Reburn เริ่มแล้ว', 'info');
    try {
      const resp = await fetch(`/api/timeline/jobs/${this.state.jobId}/clips/${this.state.currentClip.clipIndex}/reburn`, {
        method: 'POST',
        headers: { 'Authorization': `Bearer ${this.state.token}` }
      });
      if (!resp.ok) throw new Error(await resp.text());
      this.toast('Reburn เสร็จ!', 'success');
      this.refreshList();
    } catch (e) {
      this.toast('Reburn failed: ' + e.message, 'error');
    }
  },

  closeEditor() {
    document.getElementById('tl-editor-modal').style.display = 'none';
    this.state.currentClip = null;
  },

  async exportSelected() {
    const selected = this.state.clips.filter(c => c._selected !== false && c.status === 'done');
    if (selected.length === 0) {
      this.toast('เลือกคลิปอย่างน้อย 1', 'warn');
      return;
    }
    this.toast(`กำลัง export ${selected.length} คลิป...`, 'info');
    for (const c of selected) {
      this.downloadClip(c);
    }
  },

  async exportAll() {
    const done = this.state.clips.filter(c => c.status === 'done');
    if (done.length === 0) {
      this.toast('ไม่มีคลิปที่เสร็จ', 'warn');
      return;
    }
    this.toast(`กำลัง export ${done.length} คลิป...`, 'info');
    done.forEach(c => this.downloadClip(c));
  },

  downloadClip(clip) {
    if (!clip.outputPath) {
      this.toast('คลิปนี้ยังไม่มี output', 'error');
      return;
    }
    const filename = `clip_${String(clip.clipIndex).padStart(2, '0')}_burned.mp4`;
    const url = `/api/timeline/jobs/${this.state.jobId}/download/${encodeURIComponent(filename)}`;
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
  },

  fmtSize(bytes) {
    if (!bytes) return '0B';
    if (bytes < 1024) return bytes + 'B';
    if (bytes < 1024*1024) return (bytes/1024).toFixed(1) + 'KB';
    if (bytes < 1024*1024*1024) return (bytes/1024/1024).toFixed(1) + 'MB';
    return (bytes/1024/1024/1024).toFixed(2) + 'GB';
  },

  fmtTime(s) {
    if (s == null) return '00:00';
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const sec = Math.floor(s % 60);
    const ms = Math.floor((s - Math.floor(s)) * 1000);
    return `${String(h).padStart(2,'0')}:${String(m).padStart(2,'0')}:${String(sec).padStart(2,'0')}.${String(ms).padStart(3,'0')}`;
  },

  escape(s) {
    return String(s || '').replace(/[<>&"]/g, c => ({'<': '&lt;', '>': '&gt;', '&': '&amp;', '"': '&quot;'})[c]);
  },

  toast(msg, type) {
    if (window.Toast && window.Toast.show) {
      window.Toast.show(msg, type);
    } else {
      console.log('[Toast]', msg);
    }
  }
};

window.TimelinePage = TimelinePage;


// Expose for E2E tests
window.__autosu_api = api;
window.__autosu_store = Store;
window.__autosu_ratelimit_ui = UIRateLimit;
