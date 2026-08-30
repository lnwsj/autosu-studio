// ClipForge main UI controller
// Wires dropzone -> configure -> transcribe -> edit -> export

import * as api from './api.js';
import { renderCues } from './ui/cueEditor.js';
import { toast } from './ui/toasts.js';

const RECENTS_KEY = 'clipforge.recents.v1';

const state = {
  file: null,
  jobId: null,
  cues: [],
  ws: null,
};

const $ = (id) => document.getElementById(id);

// ---------------------- Theme ----------------------
function applyTheme(theme) {
  document.documentElement.dataset.theme = theme;
  $('theme-toggle').textContent = theme === 'light' ? '🌤' : '🌙';
  try { localStorage.setItem('clipforge.theme', theme); } catch {}
}
applyTheme(localStorage.getItem('clipforge.theme') || 'dark');
$('theme-toggle').addEventListener('click', () => {
  const cur = document.documentElement.dataset.theme || 'dark';
  applyTheme(cur === 'dark' ? 'light' : 'dark');
});

// ---------------------- Recents ----------------------
function loadRecents() {
  try { return JSON.parse(localStorage.getItem(RECENTS_KEY) || '[]'); }
  catch { return []; }
}
function pushRecent(name) {
  const list = loadRecents().filter((n) => n !== name);
  list.unshift(name);
  try { localStorage.setItem(RECENTS_KEY, JSON.stringify(list.slice(0, 8))); } catch {}
  renderRecents();
}
function renderRecents() {
  const host = $('recent-list');
  if (!host) return;
  const list = loadRecents();
  host.innerHTML = '';
  list.forEach((name) => {
    const el = document.createElement('div');
    el.className = 'recent-item';
    el.textContent = name;
    el.title = 'Pick this file again';
    el.addEventListener('click', () => {
      toast(`"${name}" — please drop the file again (browser security)`, 'info');
    });
    host.appendChild(el);
  });
}
renderRecents();

// ---------------------- Stepper ----------------------
const steps = {
  1: () => $('panel-drop'),
  2: () => $('panel-config'),
  3: () => $('panel-progress'),
  4: () => $('panel-edit'),
  5: () => $('panel-export'),
};
let currentStep = 1;
function gotoStep(n) {
  currentStep = n;
  Object.entries(steps).forEach(([k, fn]) => {
    const el = fn();
    if (el) el.classList.toggle('hidden', Number(k) !== n);
  });
  document.querySelectorAll('.stepper .step').forEach((b) => {
    const sk = Number(b.dataset.step);
    b.classList.toggle('active', sk === n);
    b.classList.toggle('done', sk < n);
  });
}
document.querySelectorAll('.stepper .step').forEach((b) => {
  b.addEventListener('click', () => {
    const target = Number(b.dataset.step);
    if (target <= currentStep) gotoStep(target);
  });
});

// ---------------------- Step 1: dropzone ----------------------
const dz = $('dropzone');
const fileInput = $('file-input');

function handleFile(file) {
  if (!file) return;
  const okType = file.type.startsWith('video/') || /\.(mp4|mov|mkv|webm|m4v)$/i.test(file.name);
  if (!okType) {
    toast('Please drop a video file', 'error');
    return;
  }
  state.file = file;
  dz.classList.add('has-file');
  dz.querySelector('.dz-text').innerHTML =
    `<strong>${file.name}</strong> &mdash; ${(file.size / 1024 / 1024).toFixed(1)} MB`;
  pushRecent(file.name);
  $('btn-start').disabled = false;
  if (typeof updatePreflight === 'function') updatePreflight();
  gotoStep(2);
}

dz.addEventListener('click', () => fileInput.click());
['dragover'].forEach(ev => dz.addEventListener(ev, (e) => {
  e.preventDefault();
  dz.classList.add('hover');
}));
dz.addEventListener('dragleave', () => dz.classList.remove('hover'));
dz.addEventListener('drop', (e) => {
  e.preventDefault();
  dz.classList.remove('hover');
  handleFile(e.dataTransfer.files[0]);
});
fileInput.addEventListener('change', (e) => handleFile(e.target.files[0]));

$('btn-back-1').addEventListener('click', () => gotoStep(1));

// ---------------------- Step 2: configure ----------------------
const preflightEl = $('preflight');
function updatePreflight() {
  const model = $('opt-model').value;
  const burn = $('opt-burn').checked;
  const lang = $('opt-lang').value;
  const f = state.file;
  if (!f) return;
  const sizeMb = f.size / 1024 / 1024;
  const warnings = [];
  if (sizeMb > 1500) warnings.push('Very large file — transcribe may take a while.');
  if (model === 'large-v3') warnings.push('large-v3 is the slowest — expect several minutes per minute of video.');
  if (lang === 'th' && model === 'tiny') warnings.push('tiny has weak Thai accuracy — try small or medium.');
  if (warnings.length === 0) {
    preflightEl.className = 'preflight ok';
    preflightEl.textContent = `✓ Ready — ${model} model, ${burn ? 'with' : 'no'} burn-in, ${sizeMb.toFixed(1)} MB.`;
  } else {
    preflightEl.className = 'preflight warn';
    preflightEl.textContent = '⚠ ' + warnings.join(' ');
  }
  $('btn-start').disabled = false;
}
['opt-model', 'opt-lang', 'opt-burn'].forEach((id) => {
  $(id).addEventListener('change', updatePreflight);
});

// ---------------------- Start (upload + transcribe) ----------------------
$('btn-start').addEventListener('click', async () => {
  if (!state.file) return;
  const model = $('opt-model').value;
  const language = $('opt-lang').value;
  const burn = $('opt-burn').checked;

  $('btn-start').disabled = true;
  gotoStep(3);
  $('progress-title').textContent = `Uploading ${state.file.name}…`;
  $('progress-stage').textContent = 'uploading';
  $('progress-pct').textContent = '0%';
  $('progress-fill').style.width = '0%';
  $('log-view').textContent = '';

  try {
    const out = await api.createJob(state.file, {
      model, language, burn,
      onProgress: (pct) => {
        $('progress-fill').style.width = `${(pct * 100).toFixed(0)}%`;
        $('progress-pct').textContent = `${(pct * 100).toFixed(0)}%`;
      },
    });
    state.jobId = out.job_id;
    $('progress-title').textContent = `Processing ${state.file.name}…`;

    state.ws = api.watchJob(state.jobId, (job) => {
      const pct = Math.round((job.progress || 0) * 100);
      $('progress-fill').style.width = `${pct}%`;
      $('progress-pct').textContent = `${pct}%`;
      $('progress-stage').textContent = job.stage || job.state;
      if (Array.isArray(job.log)) {
        $('log-view').textContent = job.log.slice(-50).join('\n');
      }
      if (job.state === 'ready' || job.state === 'done') {
        if (state.ws) { state.ws.close(); state.ws = null; }
        state.cues = job.cues || [];
        enterEditMode();
      } else if (job.state === 'failed') {
        if (state.ws) { state.ws.close(); state.ws = null; }
        toast('Job failed: ' + (job.error || 'unknown'), 'error', 6000);
      } else if (job.state === 'cancelled') {
        if (state.ws) { state.ws.close(); state.ws = null; }
        toast('Cancelled', 'info');
      }
    });
  } catch (err) {
    toast('Upload failed: ' + err.message, 'error');
    $('btn-start').disabled = false;
    gotoStep(2);
  }
});

$('btn-cancel').addEventListener('click', async () => {
  if (!state.jobId) return;
  await api.deleteJob(state.jobId).catch(() => {});
  if (state.ws) { state.ws.close(); state.ws = null; }
  toast('Cancelled', 'info');
  gotoStep(1);
});

// ---------------------- Step 4: cue editor ----------------------
function enterEditMode() {
  const tbody = $('cue-tbody');
  renderCues(tbody, state.cues, {
    onChange: (cues) => { state.cues = cues; },
    onDelete: (cues) => { state.cues = cues; },
  });
  gotoStep(4);
}
$('btn-add-cue').addEventListener('click', () => {
  if (!state.cues.length) {
    state.cues.push({ start: 0, end: 2, text: '' });
  } else {
    const last = state.cues[state.cues.length - 1];
    state.cues.push({ start: last.end, end: last.end + 2, text: '' });
  }
  const tbody = $('cue-tbody');
  renderCues(tbody, state.cues, {
    onChange: (cues) => { state.cues = cues; },
    onDelete: (cues) => { state.cues = cues; },
  });
});
$('btn-reburn').addEventListener('click', async () => {
  if (!state.jobId) return;
  $('btn-reburn').disabled = true;
  toast('Re-burning…', 'info');
  try {
    await api.updateCues(state.jobId, state.cues);
    state.ws = api.watchJob(state.jobId, (job) => {
      if (job.state === 'done' || job.state === 'ready') {
        if (state.ws) { state.ws.close(); state.ws = null; }
        toast('Re-burn complete', 'success');
        enterExportMode();
      } else if (job.state === 'failed') {
        if (state.ws) { state.ws.close(); state.ws = null; }
        toast('Re-burn failed: ' + (job.error || ''), 'error');
        $('btn-reburn').disabled = false;
      }
    });
  } catch (err) {
    toast('Re-burn failed: ' + err.message, 'error');
    $('btn-reburn').disabled = false;
  }
});
$('btn-next-export').addEventListener('click', enterExportMode);

// ---------------------- Step 5: export ----------------------
function enterExportMode() {
  const jobId = state.jobId;
  if (!jobId) return;
  // video preview — backend serves the burned mp4
  const player = $('preview-player');
  player.src = api.exportUrl(jobId, 'mp4');
  $('btn-export-mp4').href = api.exportUrl(jobId, 'mp4');
  $('btn-export-srt').href = api.exportUrl(jobId, 'srt');
  $('btn-export-vtt').href = api.exportUrl(jobId, 'vtt');
  gotoStep(5);
}
$('btn-back-edit').addEventListener('click', () => gotoStep(4));
$('btn-new').addEventListener('click', () => {
  state.file = null;
  state.jobId = null;
  state.cues = [];
  dz.classList.remove('has-file');
  dz.querySelector('.dz-text').innerHTML =
    'Drag & drop a video here, or <button id="browse-btn" class="link">browse</button>';
  gotoStep(1);
});

// ---------------------- Initial backend ping ----------------------
(async () => {
  try {
    const r = await api.runtime();
    console.log('ClipForge backend ready:', r);
  } catch (e) {
    console.warn('Backend not reachable yet:', e);
  }
})();
