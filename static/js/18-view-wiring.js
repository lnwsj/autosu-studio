      const stepBtn = e.target.closest('.wizard-step');
      if (stepBtn && !stepBtn.disabled) {
        const target = Number(stepBtn.dataset.step);
        if (target <= Wizard.maxReachedStep()) {
          Wizard.goToStep(target);
        }
      }
      const next = e.target.closest('.wizard-next');
      if (next) {
        const from = Number(next.dataset.from);
        Wizard.goToStep(from + 1);
      }
      const prev = e.target.closest('.wizard-prev');
      if (prev) {
        const from = Number(prev.dataset.from);
        Wizard.goToStep(from - 1);
      }
    });
    // Bind model radio buttons
    document.addEventListener('change', (e) => {
      if (e.target.name === 'opt-model-radio') {
        const sel = $('#opt-model');
        if (sel) sel.value = e.target.value;
        NewJobPage.refreshSubmit();
        NewJobPage.checkPreflight();
      }
    });
  },
  maxReachedStep() {
    // Track the max step user has unlocked
    return Number(document.getElementById('wizard-stepper')?.dataset?.max || 1);
  },
  setMaxStep(n) {
    const el = document.getElementById('wizard-stepper');
    if (el) el.dataset.max = String(Math.max(Number(el.dataset.max || 1), n));
  },
  goToStep(n) {
    n = Math.max(1, Math.min(7, n));
    Wizard.currentStep = n;
    // Hide all panels
    $$('[data-wizard-panel]').forEach((p) => p.style.display = 'none');
    // Show target panel
    const panel = document.querySelector(`[data-wizard-panel="${n}"]`);
    if (panel) panel.style.display = '';
    // Update stepper
    $$('.wizard-step').forEach((b) => {
      b.classList.toggle('active', Number(b.dataset.step) === n);
      const stepNum = Number(b.dataset.step);
      b.classList.toggle('done', stepNum < n);
    });
    // Trigger step-specific actions
    Wizard.onEnterStep(n);
  },
  onEnterStep(n) {
    if (n === 2) {
      // AI Analysis — re-trigger suggest if not already done
      NewJobPage.checkAiSuggest();
    } else if (n === 6) {
      // Preflight — re-run
      NewJobPage.checkPreflight();
    } else if (n === 7) {
      // Submit — show summary
      Wizard.renderSummary();
      NewJobPage.refreshSubmit();
    }
  },
  unlockStep(n) {
    const btn = document.querySelector(`.wizard-step[data-step="${n}"]`);
    if (btn) btn.disabled = false;
    Wizard.setMaxStep(n);
  },
  renderSummary() {
    const target = NewJobPage.queue.find((q) => q.status === 'pending' || q.status === 'done');
    const lang = $('#opt-language')?.value || 'auto';
    const pos = $('#opt-position')?.value || 'middle';
    const words = $('#opt-words')?.value || '4';
    const color = $('#opt-font-color')?.value || '#FFFFFF';
    const model = $('#opt-model')?.value || 'large';
    const spellfix = $('#opt-spellfix')?.checked ?? true;
    const tpl = Store.selectedTemplate || 'default';
    const tplObj = Store.templates.find((t) => t.id === tpl);
    const fileName = target?.file?.name || '(no file)';
    const fileSize = target?.file ? fmt.bytes(target.file.size) : '?';
    const el = $('#wizard-summary');
    if (!el) return;
    el.innerHTML = `
      <div class="summary-row"><span>📁 File:</span><strong>${escapeHtml(fileName)} (${fileSize})</strong></div>
      <div class="summary-row"><span>🎨 Style:</span><strong>${escapeHtml(tplObj?.name || tpl)}</strong></div>
      <div class="summary-row"><span>🌐 Language:</span><strong>${escapeHtml(lang)}</strong></div>
      <div class="summary-row"><span>📍 Position:</span><strong>${escapeHtml(pos)}</strong></div>
      <div class="summary-row"><span>📏 Max words/line:</span><strong>${escapeHtml(words)}</strong></div>
      <div class="summary-row"><span>🤖 Model:</span><strong>${escapeHtml(model)}</strong></div>
      <div class="summary-row"><span>✨ AI spellfix:</span><strong>${spellfix ? 'Yes' : 'No'}</strong></div>
      <div class="summary-row"><span>🖍 Font color:</span><strong style="color:${color}">${escapeHtml(color)}</strong></div>
    `;
  },
};

// Hook the wizard into the NewJobPage flow
const _origHandleFile = NewJobPage?.handleFile;
// Patch refreshSubmit to also advance wizard
const _origRefreshSubmit = NewJobPage?.refreshSubmit;
NewJobPage.refreshSubmit = function() {
  if (_origRefreshSubmit) _origRefreshSubmit.call(this);
  // If file is uploaded, unlock step 2
  const ok = this.queue.length > 0 && this.queue.some((q) => q.status === 'done');
  if (ok) {
    Wizard.unlockStep(2);
    // Auto-advance to step 2 when first file done
    if (Wizard.currentStep === 1) {
      setTimeout(() => Wizard.goToStep(2), 200);
    }
  }
  // Unlock final step whenever submit is enabled
  if (!$('#btn-submit-job')?.disabled) Wizard.unlockStep(7);
};
// Hook template selection to unlock step 4
const _origRenderTemplates = NewJobPage?.renderTemplates;
// After render, bind additional handler: when user picks template, unlock next
// (this is handled in the existing template card click via the existing click handler)

// Hook the preview apply to also unlock next step
const _origCheckAiSuggest = NewJobPage?.checkAiSuggest;
NewJobPage.checkAiSuggest = async function() {
  if (_origCheckAiSuggest) await _origCheckAiSuggest.call(this);
  // When AI suggest loads, unlock step 3
  if (this.aiSuggest.last) Wizard.unlockStep(3);
};


// ---------------------------------------------------------------------------
// TEMPLATE PREVIEW MODAL — Sprint 2 feature
// ---------------------------------------------------------------------------
let _previewModalEl = null;

function ensurePreviewModal() {
  if (_previewModalEl) return _previewModalEl;
  const div = document.createElement('div');
  div.id = 'tpl-preview-modal';
  div.className = 'modal-backdrop hidden';
  div.innerHTML = `
    <div class="modal-box tpl-preview-box">
      <div class="modal-header">
        <h3 id="tpl-preview-title">Template Preview</h3>
        <button class="btn btn-ghost btn-close-preview" type="button" aria-label="Close">×</button>
      </div>
      <div class="modal-body" id="tpl-preview-body">
        <div class="tpl-preview-loading">Loading preview…</div>
      </div>
      <div class="modal-footer">
        <span class="tpl-preview-meta" id="tpl-preview-meta"></span>
        <button class="btn btn-ghost btn-close-preview" type="button" data-i18n="common.close">Close</button>
      </div>
    </div>`;
  document.body.appendChild(div);
  // Close handlers
  div.addEventListener('click', (e) => {
    if (e.target === div || e.target.classList.contains('btn-close-preview')) {
      closeTemplatePreview();
    }
  });
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !div.classList.contains('hidden')) closeTemplatePreview();
  });
  _previewModalEl = div;
  return div;
}

function openTemplatePreview(templateId, templateName) {
  const modal = ensurePreviewModal();
  const body = modal.querySelector('#tpl-preview-body');
  const title = modal.querySelector('#tpl-preview-title');
  const meta = modal.querySelector('#tpl-preview-meta');
  title.textContent = `▶ ${templateName} — Preview`;
  body.innerHTML = '<div class="tpl-preview-loading">⏳ Rendering 5s preview…</div>';
  meta.textContent = '';
  modal.classList.remove('hidden');
  // Use the current font color if available
  const fontColor = $('#opt-font-color')?.value || null;
  const url = new URL('/api/subtitle/preview/' + encodeURIComponent(templateId), location.origin);
  if (fontColor) url.searchParams.set('font_color', fontColor);
  fetch(url, { headers: { Authorization: `Bearer ${Store.accessToken}` } })
    .then((r) => r.json())
    .then((data) => {
      if (data.detail) throw new Error(data.detail);
      const fullUrl = data.url.startsWith('http') ? data.url : location.origin + data.url;
      body.innerHTML = `
        <video class="tpl-preview-video" controls autoplay loop muted playsinline>
          <source src="${escapeHtml(fullUrl)}" type="video/mp4" />
        </video>
        <p class="tpl-preview-note">Sample: 5s test pattern with "${escapeHtml(templateName)}" template applied</p>
      `;
      meta.textContent = `${(data.size_bytes/1024).toFixed(0)} KB · ${data.cached ? 'cached' : 'first render: ' + data.render_ms + 'ms'}`;
    })
    .catch((err) => {
      body.innerHTML = `<div class="tpl-preview-error">❌ ${escapeHtml(err.message || String(err))}</div>`;
    });
}

function closeTemplatePreview() {
  if (!_previewModalEl) return;
  _previewModalEl.classList.add('hidden');
  const body = _previewModalEl.querySelector('#tpl-preview-body');
  if (body) body.innerHTML = '<div class="tpl-preview-loading">Loading preview…</div>';
  // Stop any playing video
  const v = _previewModalEl.querySelector('video');
  if (v) v.pause();
}

// ===========================================================================
