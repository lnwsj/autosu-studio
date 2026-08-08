// 12.6. NORMALIZE PAGE (preprocess video before subtitle)
// ---------------------------------------------------------------------------
const NormalizePage = {
  inputPath: null,
  filename: null,
  size: 0,
  probe: null,

  refresh() {
    NormalizePage.loadDefaults();
    NormalizePage.wireEvents();
  },

  async loadDefaults() {
    try {
      const r = await api('GET', '/api/normalize/defaults');
      const s = r.settings || {};
      $('#norm-resolution').value = s.target_resolution || '';
      $('#norm-fps').value = s.target_fps || '';
      $('#norm-aspect').value = s.target_aspect || '';
      $('#norm-codec').value = s.video_codec || 'libx264';
      $('#norm-crf').value = s.video_crf || 18;
      $('#norm-lufs').value = s.audio_lufs == null ? '' : String(s.audio_lufs);
      $('#norm-sample-rate').value = s.audio_sample_rate || '';
      $('#norm-channels').value = s.audio_channels || '';
      $('#norm-auto-color').checked = !!s.auto_color;
      $('#norm-brightness').value = s.brightness ?? 0;
      $('#norm-contrast').value = s.contrast ?? 1;
      $('#norm-saturation').value = s.saturation ?? 1;
      $('#norm-trim-start').value = s.trim_start_sec ?? 0;
      $('#norm-trim-end').value = s.trim_end_sec ?? '';
    } catch (e) {
      // First load — defaults from backend will be empty, fine
    }
  },

  wireEvents() {
    // File picker
    const dz = $('#norm-dropzone');
    const fi = $('#norm-file-input');
    if (dz && !dz.dataset.normWired) {
      dz.addEventListener('click', () => fi.click());
      dz.addEventListener('dragover', (e) => { e.preventDefault(); dz.classList.add('drag'); });
      dz.addEventListener('dragleave', () => dz.classList.remove('drag'));
      dz.addEventListener('drop', (e) => {
        e.preventDefault();
        dz.classList.remove('drag');
        if (e.dataTransfer.files.length) NormalizePage.handleFile(e.dataTransfer.files[0]);
      });
      fi.addEventListener('change', (e) => {
        if (e.target.files.length) NormalizePage.handleFile(e.target.files[0]);
      });
      dz.dataset.normWired = '1';
    }
    // Buttons
    const previewBtn = $('#norm-preview');
    if (previewBtn && !previewBtn.dataset.wired) {
      previewBtn.addEventListener('click', () => NormalizePage.preview());
      previewBtn.dataset.wired = '1';
    }
    const runBtn = $('#norm-run');
    if (runBtn && !runBtn.dataset.wired) {
      runBtn.addEventListener('click', () => NormalizePage.run());
      runBtn.dataset.wired = '1';
    }
    const saveBtn = $('#norm-save-defaults');
    if (saveBtn && !saveBtn.dataset.wired) {
      saveBtn.addEventListener('click', () => NormalizePage.saveDefaults());
      saveBtn.dataset.wired = '1';
    }
  },

  buildSettings() {
    return {
      target_resolution: $('#norm-resolution').value || null,
      target_fps: $('#norm-fps').value ? Number($('#norm-fps').value) : null,
      target_aspect: $('#norm-aspect').value || null,
      video_codec: $('#norm-codec').value || 'libx264',
      video_crf: Number($('#norm-crf').value || 18),
      video_preset: 'fast',
      audio_lufs: $('#norm-lufs').value ? Number($('#norm-lufs').value) : null,
      audio_sample_rate: $('#norm-sample-rate').value ? Number($('#norm-sample-rate').value) : null,
      audio_channels: $('#norm-channels').value ? Number($('#norm-channels').value) : null,
      audio_bitrate: '192k',
      auto_color: $('#norm-auto-color').checked,
      brightness: Number($('#norm-brightness').value || 0),
      contrast: Number($('#norm-contrast').value || 1),
      saturation: Number($('#norm-saturation').value || 1),
      trim_start_sec: Number($('#norm-trim-start').value || 0),
      trim_end_sec: $('#norm-trim-end').value ? Number($('#norm-trim-end').value) : null,
    };
  },

  async handleFile(file) {
    NormalizePage.filename = file.name;
    NormalizePage.size = file.size;
    $('#norm-upload-progress').classList.remove('hidden');
    $('#norm-upload-filename').textContent = file.name;
    $('#norm-upload-pct').textContent = '0%';
    $('#norm-upload-bar').style.width = '0%';
    $('#norm-probe').classList.add('hidden');
    $('#norm-result').classList.add('hidden');
    try {
      // Init upload
      const init = await api('POST', '/api/uploads/init', { filename: file.name, size: file.size });
      NormalizePage.uploadId = init.upload_id;
      // Upload chunk
      const bar = $('#norm-upload-bar');
      const pctEl = $('#norm-upload-pct');
      // Fake progress (single chunk)
      bar.style.width = '40%'; pctEl.textContent = '40%';
      const resp = await fetch(`${API}/api/uploads/${init.upload_id}/chunk?index=0`, {
        method: 'POST',
        headers: { Authorization: `Bearer ${Store.accessToken}`, 'Content-Type': 'application/octet-stream' },
        body: file,
      });
      if (!resp.ok) throw new Error(`upload failed: ${resp.status}`);
      bar.style.width = '90%'; pctEl.textContent = '90%';
      // Complete (without creating a subtitle job — for normalize-only we use the
      // uploaded file directly via the input_path the server returns)
      const comp = await api('POST', `/api/uploads/${init.upload_id}/complete`, { filename: file.name });
      NormalizePage.inputPath = comp.input_path;
      bar.style.width = '100%'; pctEl.textContent = '100%';
      // Probe
      const probe = await api('POST', '/api/normalize/probe', { input_path: comp.input_path });
      NormalizePage.probe = probe;
      $('#norm-probe').classList.remove('hidden');
      $('#norm-probe-info').innerHTML = `
        <strong>${escapeHtml(file.name)}</strong> ·
        ${probe.width}×${probe.height} ·
        ${probe.fps.toFixed(2)} fps ·
        ${fmt.bytes(probe.size_bytes)} ·
        ${probe.duration_sec.toFixed(1)}s ·
        <span style="color:var(--text-faint)">video: ${escapeHtml(probe.video_codec)}, audio: ${escapeHtml(probe.audio_codec || 'none')}</span>
      `;
      // Enable buttons
      $('#norm-preview').disabled = false;
      $('#norm-run').disabled = false;
    } catch (e) {
      toast('Upload/probe failed: ' + e.message, 'error');
    }
  },

  async preview() {
    if (!NormalizePage.inputPath) return;
    $('#norm-result').classList.remove('hidden');
    $('#norm-result').innerHTML = 'Rendering 5s preview… (ffmpeg 2-pass)';
    try {
      const r = await api('POST', '/api/normalize/preview', {
        input_path: NormalizePage.inputPath,
        settings: NormalizePage.buildSettings(),
      });
      $('#norm-result').innerHTML = `
        <div class="form-hint">Preview ready: ${escapeHtml(r.preview_path)} (${fmt.bytes(r.size_bytes)}, ${r.duration_sec.toFixed(1)}s)</div>
        <video controls style="max-width:100%; margin-top:0.5rem; border-radius:var(--radius);" src="file://${r.preview_path}"></video>
      `;
    } catch (e) {
      $('#norm-result').innerHTML = `<div class="form-hint" style="color:var(--danger);">Preview failed: ${escapeHtml(e.message)}</div>`;
    }
  },

  async run() {
    if (!NormalizePage.inputPath) return;
    try {
      const r = await api('POST', '/api/normalize/run', {
        input_path: NormalizePage.inputPath,
        filename: NormalizePage.filename,
        settings: NormalizePage.buildSettings(),
      });
      toast(`Normalize job queued: ${r.job_id.slice(0, 8)}`, 'success');
      location.hash = `#/jobs/${r.job_id}`;
    } catch (e) {
      toast('Run failed: ' + e.message, 'error');
    }
  },

  async saveDefaults() {
    try {
      await api('POST', '/api/normalize/defaults', { settings: NormalizePage.buildSettings() });
      toast('Defaults saved', 'success');
    } catch (e) {
      toast('Save failed: ' + e.message, 'error');
    }
  },
};

// ---------------------------------------------------------------------------
