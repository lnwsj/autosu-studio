// 16. TIMELINE STUDIO PAGE
// ===========================================================================
const TimelinePage = {
  state: {
    jobId: null,
    clips: [],  // {file, status, clipIndex, cues, ...}
    currentClip: null,  // for editor
    token: null,
  },
  MAX_CLIPS: 5,

  async init() {
    console.log('[Timeline] init');
    this.state.token = localStorage.getItem('access_token') || '';
    this.setupDropzone();
    this.setupButtons();
    this.refreshList();
  },

  setupDropzone() {
    const dz = document.getElementById('tl-dropzone');
    const input = document.getElementById('tl-file-input');
    if (!dz || !input) return;

    ['dragenter', 'dragover'].forEach(ev => {
      dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.add('dragover'); });
    });
    ['dragleave', 'drop'].forEach(ev => {
      dz.addEventListener(ev, e => { e.preventDefault(); dz.classList.remove('dragover'); });
    });
    dz.addEventListener('drop', e => {
      const files = Array.from(e.dataTransfer.files).filter(f => f.type.startsWith('video/'));
      this.handleFiles(files);
    });
    dz.addEventListener('click', () => input.click());
    input.addEventListener('change', e => {
      this.handleFiles(Array.from(e.target.files));
      e.target.value = '';
    });
  },

  setupButtons() {
    document.getElementById('tl-clear-btn')?.addEventListener('click', () => this.clearAll());
    document.getElementById('tl-process-btn')?.addEventListener('click', () => this.processAll());
    document.getElementById('tl-editor-close')?.addEventListener('click', () => this.closeEditor());
    document.getElementById('tl-add-cue-btn')?.addEventListener('click', () => this.addCue());
    document.getElementById('tl-save-cues-btn')?.addEventListener('click', () => this.saveCues());
    document.getElementById('tl-ai-fix-btn')?.addEventListener('click', () => this.aiFix());
    document.getElementById('tl-reburn-btn')?.addEventListener('click', () => this.reburn());
    document.getElementById('tl-export-selected-btn')?.addEventListener('click', () => this.exportSelected());
    document.getElementById('tl-export-all-btn')?.addEventListener('click', () => this.exportAll());
  },

  async handleFiles(files) {
    console.log('[Timeline] handleFiles called with', files.length, 'files');
    if (!files.length) return;
    const remaining = this.MAX_CLIPS - this.state.clips.length;
    if (remaining <= 0) {
      this.toast(`สูงสุด ${this.MAX_CLIPS} คลิป`, 'error');
      return;
    }
    const toUpload = files.slice(0, remaining);
    if (toUpload.length < files.length) {
      this.toast(`อัปโหลดได้แค่ ${remaining} คลิปเพิ่ม (สูงสุด ${this.MAX_CLIPS})`, 'warn');
    }
    // Create job if needed
    if (!this.state.jobId) {
      await this.createJob();
    }
    // Upload each
    for (let i = 0; i < toUpload.length; i++) {
      const clipIdx = this.state.clips.length + i;
      await this.uploadOneClip(toUpload[i], clipIdx);
    }
    this.refreshList();
  },

  async createJob() {
    console.log('[Timeline] createJob called');
    try {
      const resp = await fetch('/api/timeline/jobs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${this.state.token}` },
        body: JSON.stringify({ settings: { ai_spellfix_before_burn: true } })
      });
      console.log('[Timeline] createJob response:', resp.status);
      if (!resp.ok) {
        const errTxt = await resp.text();
        console.log('[Timeline] createJob err:', errTxt);
        throw new Error(`Create job failed: ${resp.status}`);
      }
      const data = await resp.json();
      console.log('[Timeline] job created:', data.id);
      this.state.jobId = data.id;
      this.state.clips = [];
      // Expose for E2E
      if (window.__autosu_store) {
        window.__autosu_store.timelineJobId = data.id;
      }
    } catch (e) {
      console.error('[Timeline] createJob error:', e);
      this.toast('Create job failed: ' + e.message, 'error');
    }
  },

  async uploadOneClip(file, clipIndex) {
    console.log('[Timeline] uploadOneClip:', file.name, 'idx:', clipIndex, 'jobId:', this.state.jobId);
    try {
      const fd = new FormData();
      fd.append('file', file);
      const url = `/api/timeline/jobs/${this.state.jobId}/upload?clip_index=${clipIndex}`;
      const resp = await fetch(url, {
        method: 'POST',
        headers: { 'Authorization': `Bearer ${this.state.token}` },
        body: fd
      });
      console.log('[Timeline] upload response:', resp.status);
      if (!resp.ok) {
        const errTxt = await resp.text();
        console.log('[Timeline] upload err:', errTxt);
        throw new Error(errTxt);
      }
      const data = await resp.json();
      console.log('[Timeline] upload OK:', data);
      this.state.clips.push({
        clipIndex,
        file,
        id: data.id,
        filename: data.filename,
        fileSize: data.file_size,
        duration: data.duration_sec,
        status: data.status,
        cues: data.cues || [],
        outputPath: data.output_path,
      });
      this.renderUploadGrid();
    } catch (e) {
      console.error('[Timeline] upload error:', e);
      this.toast('Upload failed: ' + e.message, 'error');
    }
  },

  renderUploadGrid() {
    const grid = document.getElementById('tl-clips-grid');
    if (!grid) return;
    grid.innerHTML = '';
    for (let i = 0; i < this.MAX_CLIPS; i++) {
      const clip = this.state.clips[i];
      const div = document.createElement('div');
      div.className = 'tl-clip-slot' + (clip ? ' filled' : '');
      if (clip) {
        div.innerHTML = `
          <div class="tl-slot-num">คลิป ${i+1}</div>
          <div class="tl-slot-name">${this.escape(clip.file.name)}</div>
          <div class="tl-slot-size">${this.fmtSize(clip.file.size)}</div>
          <button class="tl-slot-remove" data-idx="${i}">×</button>
        `;
        div.querySelector('.tl-slot-remove').addEventListener('click', (e) => {
          e.stopPropagation();
          this.removeClip(i);
        });
      } else {
        div.innerHTML = `
          <div class="tl-slot-num">คลิป ${i+1}</div>
          <div class="tl-slot-name" style="color: var(--text-faint)">ว่าง</div>
        `;
      }
      grid.appendChild(div);
    }
    const actions = document.getElementById('tl-step-actions');
    if (actions) actions.style.display = this.state.clips.length > 0 ? 'flex' : 'none';
    const processBtn = document.getElementById('tl-process-btn');
    if (processBtn) processBtn.disabled = this.state.clips.length === 0;
  },

  async removeClip(clipIndex) {
    if (!this.state.jobId) return;
    try {
      const resp = await fetch(`/api/timeline/jobs/${this.state.jobId}/clips/${clipIndex}`, {
        method: 'DELETE',
        headers: { 'Authorization': `Bearer ${this.state.token}` }
      });
      if (resp.ok) {
        this.state.clips.splice(clipIndex, 1);
        this.renderUploadGrid();
      }
    } catch (e) {
      this.toast('Remove failed: ' + e.message, 'error');
    }
  },

  async clearAll() {
    if (!this.state.jobId) return;
    if (!confirm('ล้างคลิปทั้งหมด?')) return;
    try {
      await fetch(`/api/timeline/jobs/${this.state.jobId}`, {
        method: 'DELETE',
        headers: { 'Authorization': `Bearer ${this.state.token}` }
      });
      this.state.jobId = null;
      this.state.clips = [];
      this.renderUploadGrid();
      document.getElementById('tl-step-clips').style.display = 'none';
      document.getElementById('tl-step-export').style.display = 'none';
      this.toast('ล้างทั้งหมดแล้ว', 'success');
    } catch (e) {
      this.toast('Clear failed: ' + e.message, 'error');
    }
  },

  async processAll() {
    if (!this.state.jobId) return;
    const btn = document.getElementById('tl-process-btn');
    if (btn) {
      btn.disabled = true;
      btn.textContent = '⏳ กำลังประมวลผล...';
    }
    this.toast('ประมวลผลเริ่มแล้ว (AI transcription + Burn) — อาจใช้เวลา 2-5 นาที', 'info');
    try {
      const resp = await fetch(`/api/timeline/jobs/${this.state.jobId}/process`, {
        method: 'POST',
        headers: { 'Authorization': `Bearer ${this.state.token}` }
      });
      if (!resp.ok) {
        const err = await resp.text();
        throw new Error(err);
      }
      this.toast('ประมวลผลเสร็จ!', 'success');
      this.refreshList();
    } catch (e) {
      this.toast('Process failed: ' + e.message, 'error');
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.textContent = '🤖 ประมวลผลทั้งหมด (AI)';
      }
    }
  },

  async refreshList() {
    if (!this.state.jobId) {
      this.renderUploadGrid();
      return;
    }
    try {
      const resp = await fetch(`/api/timeline/jobs/${this.state.jobId}`, {
        headers: { 'Authorization': `Bearer ${this.state.token}` }
      });
      if (!resp.ok) return;
      const job = await resp.json();
