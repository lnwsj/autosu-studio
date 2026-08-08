// 12.3. GALLERY PAGE (public, no auth)
// ---------------------------------------------------------------------------
const GalleryPage = {
  page: 0,
  limit: 12,
  loading: false,
  async refresh() {
    const grid = $('#gallery-grid');
    if (!grid) return;
    if (GalleryPage.loading) return;
    GalleryPage.loading = true;
    try {
      const r = await api('GET', `/api/gallery/recent?limit=${GalleryPage.limit}&offset=${GalleryPage.page * GalleryPage.limit}`, null, { noAuth: true });
      if (GalleryPage.page === 0) grid.innerHTML = '';
      if (!r.jobs || r.jobs.length === 0) {
        if (GalleryPage.page === 0) {
          grid.innerHTML = `<p class="form-hint" style="text-align:center; padding:1rem; grid-column: 1 / -1;" data-i18n="gallery.empty">${escapeHtml(t('gallery.empty'))}</p>`;
        }
        return;
      }
      const html = r.jobs.map((j) => {
        const isVideo = (j.filename || '').match(/\.(mp4|mov|webm|mkv)$/i);
        const downloadUrl = `${API}/api/gallery/jobs/${j.id}/download/${encodeURIComponent(j.filename.split('.')[0] + '.autosu.mp4')}`;
        return `
          <div class="gallery-card">
            <div class="gallery-card-thumb" data-job-id="${j.id}">
              ${isVideo ? `<video src="${downloadUrl}" muted preload="metadata" playsinline></video>` : ''}
              <div class="play-overlay">▶</div>
            </div>
            <div class="gallery-card-info">
              <div class="gallery-card-title" title="${escapeHtml(j.filename)}">${escapeHtml(j.filename)}</div>
              <div class="gallery-card-meta">
                <span class="gallery-card-template">${escapeHtml(j.template_id)}</span>
                <span>${fmt.bytes(j.output_bytes)}</span>
              </div>
              <div class="gallery-card-meta">
                <span>${escapeHtml(t('gallery.by'))} ${escapeHtml(j.display_name)}</span>
                <span>${(j.finished_at || '').slice(0, 10)}</span>
              </div>
              <div class="gallery-actions">
                <button class="btn btn-ghost gallery-download" data-url="${downloadUrl}" data-filename="${escapeHtml(j.filename.split('.')[0] + '.autosu.mp4')}">${escapeHtml(t('gallery.download'))}</button>
              </div>
            </div>
          </div>
        `;
      }).join('');
      grid.insertAdjacentHTML('beforeend', html);
      // Wire up
      grid.querySelectorAll('.gallery-download').forEach((b) => {
        b.addEventListener('click', (e) => {
          e.stopPropagation();
          GalleryPage.downloadFile(b.dataset.url, b.dataset.filename);
        });
      });
      grid.querySelectorAll('.gallery-card').forEach((card) => {
        const v = card.querySelector('video');
        card.addEventListener('mouseenter', () => v && v.play().catch(() => {}));
        card.addEventListener('mouseleave', () => v && v.pause());
      });
    } catch (e) {
      console.warn('gallery load failed:', e);
    } finally {
      GalleryPage.loading = false;
    }
  },
  async downloadFile(url, filename) {
    try {
      const r = await fetch(url);
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const blob = await r.blob();
      triggerDownload(blob, filename);
    } catch (e) {
      toast('Download failed: ' + e.message, 'error');
    }
  },
  async loadMore() {
    GalleryPage.page += 1;
    await GalleryPage.refresh();
  },
};

// ---------------------------------------------------------------------------
