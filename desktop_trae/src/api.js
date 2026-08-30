// API client + WebSocket helper for ClipForge.
// Backend URL is auto-discovered:
//   - Production (Tauri): the Rust shell rewrites window.location to the sidecar URL
//   - Dev (vite): use Vite's proxy via same-origin relative URLs
//   - Dev (no vite proxy): set VITE_BACKEND in .env

function backendBase() {
  if (window.__CLIPFORGE_BACKEND__) return window.__CLIPFORGE_BACKEND__;
  if (import.meta.env && import.meta.env.VITE_BACKEND) {
    return import.meta.env.VITE_BACKEND;
  }
  // In dev, assume Vite proxy is forwarding /jobs /healthz /runtime /ws to backend.
  return '';
}

export function setBackend(url) {
  window.__CLIPFORGE_BACKEND__ = url;
}

export async function healthz() {
  const r = await fetch(`${backendBase()}/healthz`);
  return r.json();
}

export async function runtime() {
  const r = await fetch(`${backendBase()}/runtime`);
  return r.json();
}

export async function listJobs() {
  const r = await fetch(`${backendBase()}/jobs`);
  return r.json();
}

export async function getJob(id) {
  const r = await fetch(`${backendBase()}/jobs/${id}`);
  if (!r.ok) throw new Error(`job ${id} not found`);
  return r.json();
}

export async function deleteJob(id) {
  const r = await fetch(`${backendBase()}/jobs/${id}`, { method: 'DELETE' });
  return r.json();
}

export async function createJob(file, { model = 'small', language = 'th', burn = true, onProgress } = {}) {
  const fd = new FormData();
  fd.append('file', file);
  fd.append('model', model);
  fd.append('language', language);
  fd.append('burn', burn ? 'true' : 'false');

  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', `${backendBase()}/jobs`);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && onProgress) {
        onProgress(e.loaded / e.total, 'uploading');
      }
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try { resolve(JSON.parse(xhr.responseText)); }
        catch (e) { reject(e); }
      } else {
        try { reject(new Error(JSON.parse(xhr.responseText).detail || 'upload failed')); }
        catch (e) { reject(new Error(`upload failed (${xhr.status})`)); }
      }
    };
    xhr.onerror = () => reject(new Error('network error'));
    xhr.send(fd);
  });
}

export async function getCues(id) {
  const r = await fetch(`${backendBase()}/jobs/${id}/cues`);
  if (!r.ok) throw new Error('cues not available');
  return r.json();
}

export async function updateCues(id, cues) {
  const r = await fetch(`${backendBase()}/jobs/${id}/cues`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ cues }),
  });
  return r.json();
}

export function exportUrl(id, kind) {
  return `${backendBase()}/jobs/${id}/export/${kind}`;
}

// WebSocket: live progress
export function watchJob(id, onUpdate) {
  const base = backendBase();
  const wsUrl = base
    ? `${base.replace(/^http/, 'ws')}/ws/jobs/${id}`
    : `${window.location.protocol === 'https:' ? 'wss:' : 'ws:'}//${window.location.host}/ws/jobs/${id}`;
  const ws = new WebSocket(wsUrl);
  ws.onmessage = (ev) => {
    try {
      const data = JSON.parse(ev.data);
      onUpdate(data);
    } catch (e) { /* ignore */ }
  };
  ws.onclose = () => { /* may close on job done */ };
  return ws;
}
