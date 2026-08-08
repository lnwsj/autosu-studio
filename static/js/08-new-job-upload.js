          tier: complete.rate_limit.tier,
          limit: complete.rate_limit.limit,
          used: complete.rate_limit.used,
          remaining: complete.rate_limit.remaining,
          allowed: complete.rate_limit.remaining > 0,
          resets_at: complete.rate_limit.resets_at,
        };
        UIRateLimit.render();
      }
      // Navigate to first job detail
      if (idx === 0 || !NewJobPage._navigated) {
        NewJobPage._navigated = true;
        location.hash = `#/jobs/${complete.job_id}`;
      }
    } catch (err) {
      console.error('Upload failed:', err);
      item.status = 'error';
      item.error = err.message;
      NewJobPage.renderQueue();
      // Re-render rate limit (e.g. 429 already updated Store + showed modal)
      UIRateLimit.render();
      toast(`Upload failed: ${err.message}`, 'error');
    }
  },
  collectSettings() {
    const mode = $('#opt-mode') ? $('#opt-mode').value : 'normal';
    return {
      mode: mode,
      subtitle_template_id: (mode === 'easy' || mode === 'karaoke') ? 'karaoke_highlight' : Store.selectedTemplate,
      model_name: $('#opt-model').value,
      language: $('#opt-language').value,
      position: mode === 'karaoke' ? 'top' : $('#opt-position').value,
      max_words_per_line: (mode === 'easy' || mode === 'karaoke') ? 1 : (parseInt($('#opt-words').value, 10) || 4),
      font_size: mode === 'karaoke' ? 180 : undefined,
      karaoke_head_anchored: mode === 'karaoke' ? true : false,
      font_color: $('#opt-font-color').value,
      ai_spellfix_before_burn: $('#opt-spellfix').checked,
    };
  },
  refreshSubmit() {
    const ok = NewJobPage.queue.length > 0 && NewJobPage.queue.some((q) => q.status === 'done');
    $('#btn-submit-job').disabled = !ok;
    // Trigger preflight check
    if (ok) NewJobPage.checkPreflight();
  },
  preflight: { last: null, hasError: false },
  aiSuggest: { last: null, loading: false, lastKey: '' },
  async checkAiSuggest() {
    // Use the first pending file
    const target = NewJobPage.queue.find((q) => q.status === 'pending' || q.status === 'done');
    if (!target || !target.file) {
      $('#ai-suggest-panel').classList.add('hidden');
      return;
    }
    const key = `${target.file.name}|${target.file.size}`;
    if (NewJobPage.aiSuggest.lastKey === key && NewJobPage.aiSuggest.last) {
      NewJobPage.renderAiSuggest(NewJobPage.aiSuggest.last);
      return;
    }
    const panel = $('#ai-suggest-panel');
    const grid = $('#ai-suggest-grid');
    const source = $('#ai-suggest-source');
    panel.classList.remove('hidden');
    grid.innerHTML = '<div class="ai-suggest-loading">⏳ Asking AI for suggestions…</div>';
    source.textContent = '';
    NewJobPage.aiSuggest.loading = true;
    try {
      const r = await api('POST', '/api/autosu/suggest-templates', {
        filename: target.file.name,
        file_size_bytes: target.file.size,
        duration_sec: 0,  // unknown until probe
        language: $('#opt-language')?.value || 'auto',
      });
      NewJobPage.aiSuggest.last = r;
      NewJobPage.aiSuggest.lastKey = key;
      NewJobPage.renderAiSuggest(r);
    } catch (err) {
      console.warn('AI suggest failed:', err);
      grid.innerHTML = '<div class="ai-suggest-error">❌ ' + escapeHtml(err.message) + '</div>';
    } finally {
      NewJobPage.aiSuggest.loading = false;
    }
  },
  renderAiSuggest(r) {
    const panel = $('#ai-suggest-panel');
    const grid = $('#ai-suggest-grid');
    const source = $('#ai-suggest-source');
    panel.classList.remove('hidden');
    source.textContent = r.source === 'ai' ? '✨ AI-powered' : '🧠 Smart fallback';
    grid.innerHTML = '';
    for (const s of r.suggestions || []) {
      const card = document.createElement('div');
      card.className = 'ai-suggest-card';
      card.dataset.id = s.template_id;
      card.innerHTML = `
        <div class="ai-suggest-sample sample-${escapeHtml(s.sample_class)}">Aa</div>
        <div class="ai-suggest-name">${escapeHtml(s.name)}</div>
        <div class="ai-suggest-reason">${escapeHtml(s.reason)}</div>
        <button class="btn btn-primary btn-sm ai-suggest-apply" data-id="${escapeHtml(s.template_id)}" type="button">Use this</button>
      `;
      grid.appendChild(card);
    }
    // Bind apply buttons
    grid.querySelectorAll('.ai-suggest-apply').forEach((btn) => {
      btn.addEventListener('click', (ev) => {
        ev.stopPropagation();
        const tid = btn.dataset.id;
        Store.selectedTemplate = tid;
        // Update picker UI
        $$('.template-card').forEach((c) => c.classList.toggle('selected', c.dataset.id === tid));
        // Highlight this card briefly
        grid.querySelectorAll('.ai-suggest-card').forEach((c) => c.classList.remove('applied'));
        card.classList.add('applied');
        toast(`✨ Applied: ${tid}`, 'success');
        NewJobPage.refreshSubmit();
      });
    });
  },
  async checkPreflight() {
    // Pick the first pending file in queue
    const target = NewJobPage.queue.find((q) => q.status === 'pending' || q.status === 'done');
    if (!target || !target.file) {
      $('#preflight-panel').classList.add('hidden');
      return;
    }
    const settings = NewJobPage.collectSettings();
    const payload = {
      model_name: settings.model_name,
      file_size_bytes: target.file.size,
      duration_sec: 0, // we don't know duration until probe — use 0 (will assume avg)
      ai_spellfix: settings.ai_spellfix_before_burn,
    };
    try {
      const r = await api('POST', '/api/preflight/warn', payload);
      NewJobPage.preflight.last = r;
      NewJobPage.renderPreflight(r, target.file.size);
    } catch (err) {
      console.warn('Preflight check failed:', err);
      $('#preflight-panel').classList.add('hidden');
    }
  },
  renderPreflight(r, fileSize) {
    const panel = $('#preflight-panel');
    const eta = $('#preflight-eta');
    const system = $('#preflight-system');
    const warns = $('#preflight-warnings');
    panel.classList.remove('hidden');
    // ETA
    const totalSec = r.estimates.total_sec;
    let etaText = '';
    if (totalSec >= 3600) etaText = `⏱ ~${Math.round(totalSec / 60)} min`;
    else if (totalSec >= 60) etaText = `⏱ ~${Math.round(totalSec / 60)} min ${totalSec % 60}s`;
    else etaText = `⏱ ~${totalSec}s`;
    eta.textContent = etaText;
    eta.className = 'preflight-eta';
    // System
    const vramFree = r.vram_free_mb || 0;
    const modelVram = r.model.vram_mb;
    const systemText = `GPU: ${vramFree}MB free / ${modelVram}MB needed for ${r.model.name}`;
    system.textContent = systemText;
    // Warnings
    warns.innerHTML = '';
    NewJobPage.preflight.hasError = false;
    if (!r.warnings.length) {
      const div = document.createElement('div');
      div.className = 'preflight-ok';
      div.innerHTML = '✅ All clear — job should run smoothly';
      warns.appendChild(div);
    } else {
      for (const w of r.warnings) {
        const div = document.createElement('div');
        div.className = `preflight-warn preflight-${w.level}`;
        const icon = w.level === 'error' ? '❌' : w.level === 'warn' ? '⚠️' : 'ℹ️';
        div.innerHTML = `<span class="pw-icon">${icon}</span><span class="pw-msg">${escapeHtml(w.message)}</span>`;
        warns.appendChild(div);
        if (w.level === 'error') NewJobPage.preflight.hasError = true;
      }
    }
    // Block submit if any error
    const submitBtn = $('#btn-submit-job');
    if (NewJobPage.preflight.hasError) {
      submitBtn.disabled = true;
      submitBtn.title = 'Resolve errors above before starting';
    } else {
      submitBtn.disabled = false;
      submitBtn.title = '';
    }
  },
  async submit() {
    // Upload all pending files in queue
    const pending = NewJobPage.queue.map((q, i) => ({ q, i })).filter(({ q }) => q.status === 'pending');
    if (pending.length === 0) {
      const done = NewJobPage.queue.filter((q) => q.status === 'done' && q.jobId);
      if (done.length === 1) {
        location.hash = `#/jobs/${done[0].jobId}`;
      } else if (done.length > 1) {
        toast(`${done.length} jobs queued. Visit /jobs to see all.`, 'success');
        location.hash = `#/jobs`;
      }
      return;
    }
    $('#btn-submit-job').disabled = true;
    NewJobPage._navigated = false;
    // Upload serially (server worker is single-threaded anyway)
    for (const { i } of pending) {
      await NewJobPage.startUpload(i);
    }
    const done = NewJobPage.queue.filter((q) => q.status === 'done' && q.jobId);
    if (done.length === 1) {
      location.hash = `#/jobs/${done[0].jobId}`;
    } else if (done.length > 1) {
      toast(`${done.length} jobs queued. Visit /jobs to see all.`, 'success');
      location.hash = `#/jobs`;
    }
  },
  renderTemplates() {
    const grid = $('#template-picker');
    grid.innerHTML = '';
    for (const t of Store.templates) {
      const card = document.createElement('div');
      card.className = `template-card ${t.id === Store.selectedTemplate ? 'selected' : ''}`;
      card.dataset.id = t.id;
      card.innerHTML = `
        <div class="template-sample sample-${t.sample_class}">Aa</div>
        <div class="template-name">${escapeHtml(t.name)}</div>
        <div class="template-id">${escapeHtml(t.id)}</div>
        <button class="btn btn-ghost btn-tiny btn-preview-tpl" data-id="${escapeHtml(t.id)}" type="button" title="Watch 5-second preview" data-i18n-title="newjob.preview">▶ Preview</button>
      `;
      card.title = t.description;
      card.addEventListener('click', (ev) => {
        if (ev.target.closest('.btn-preview-tpl')) return; // preview button handles its own click
        Store.selectedTemplate = t.id;
        $$('.template-card', grid).forEach((c) => c.classList.toggle('selected', c.dataset.id === t.id));
        NewJobPage.refreshSubmit();
      });
      // Preview button — open modal
      const previewBtn = card.querySelector('.btn-preview-tpl');
      if (previewBtn) {
        previewBtn.addEventListener('click', (ev) => {
          ev.stopPropagation();
          openTemplatePreview(t.id, t.name);
        });
      }
      grid.appendChild(card);
    }
  },
};

// ---------------------------------------------------------------------------
