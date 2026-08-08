// 14. BOOTSTRAP
// ---------------------------------------------------------------------------
async function main() {
  Theme.load();
  setupAuthScreen();
  Router.init();
  NewJobPage.init();
  Wizard.init();
  // Header buttons
  $('#btn-theme').addEventListener('click', Theme.cycle);
  // Language switcher
  const btnLang = $('#btn-lang');
  if (btnLang) {
    btnLang.addEventListener('click', () => {
      const newLang = getLang() === 'th' ? 'en' : 'th';
      setLang(newLang);
      // Re-render current view
      const hash = location.hash || '#/dashboard';
      Router.go();
    });
  }
  // Apply i18n to current view
  applyTranslations();
  // Landing CTA: scroll to gallery
  const landingCta = $('#landing-cta-primary');
  if (landingCta) {
    landingCta.addEventListener('click', () => {
      location.hash = '#/new';
    });
  }
  // Gallery "load more" (auto when scrolling near bottom)
  if (location.hash === '#/gallery') {
    GalleryPage.page = 0;
    GalleryPage.refresh();
  }
  $('#btn-logout').addEventListener('click', () => Auth.logout());
  // Jobs list
  $('#btn-refresh-jobs').addEventListener('click', () => JobsList.refresh());
  // Job detail buttons
  $('#jd-download').addEventListener('click', () => JobDetail.download());
  $('#jd-cancel').addEventListener('click', () => JobDetail.cancel());
  $('#jd-retry').addEventListener('click', () => JobDetail.rerun());
  $('#jd-delete').addEventListener('click', () => JobDetail.deleteJob());
  // Cues editor + re-burn + export
  const jdExportSrt = $('#jd-export-srt');
  if (jdExportSrt) jdExportSrt.addEventListener('click', () => JobDetail.downloadSrt());
  const jdExportVtt = $('#jd-export-vtt');
  if (jdExportVtt) jdExportVtt.addEventListener('click', () => JobDetail.downloadVtt());
  const jdSaveCues = $('#jd-save-cues');
  if (jdSaveCues) jdSaveCues.addEventListener('click', () => JobDetail.saveCues());
  const jdCancelEdit = $('#jd-cancel-edit');
  if (jdCancelEdit) jdCancelEdit.addEventListener('click', () => JobDetail.cancelEdit());
  const jdReburn = $('#jd-reburn-btn');
  if (jdReburn) jdReburn.addEventListener('click', () => JobDetail.reburn());
  // Settings buttons
  $('#btn-save-profile').addEventListener('click', () => SettingsPage.saveProfile());
  $('#btn-save-autosu').addEventListener('click', () => SettingsPage.saveAutosu());
  // Developer page
  const devCreateBtn = $('#btn-create-token');
  if (devCreateBtn) devCreateBtn.addEventListener('click', () => DeveloperPage.createToken());
  const tokenListEl = $('#token-list');
  if (tokenListEl) {
    tokenListEl.addEventListener('click', (e) => {
      const btn = e.target.closest('[data-action="revoke"]');
      if (btn) DeveloperPage.revokeToken(btn.dataset.id);
    });
  }
  // Snippet tabs
  const snipTabs = $('#snippet-tabs');
  if (snipTabs) {
    snipTabs.addEventListener('click', (e) => {
      const tab = e.target.closest('.snippet-tab');
      if (!tab) return;
      $$('.snippet-tab').forEach(t => t.classList.remove('active'));
      tab.classList.add('active');
      DeveloperPage.currentSnip = tab.dataset.snip;
      DeveloperPage.renderSnippet();
    });
  }
  const snipCopy = $('#snippet-copy');
  if (snipCopy) {
    snipCopy.addEventListener('click', () => {
      const code = $('#snippet-code');
      if (code) {
        navigator.clipboard.writeText(code.textContent);
        toast('Copied!', 'success');
      }
    });
  }
  // Generic copy buttons
  document.addEventListener('click', (e) => {
    const btn = e.target.closest('[data-copy]');
    if (btn) {
      const el = document.getElementById(btn.dataset.copy);
      if (el) {
        navigator.clipboard.writeText(el.textContent);
        toast('Copied!', 'success');
      }
    }
  });
  // History page
  const histApply = $('#hist-apply');
  if (histApply) histApply.addEventListener('click', () => HistoryPage.applyFilters());
  const histReset = $('#hist-reset');
  if (histReset) histReset.addEventListener('click', () => HistoryPage.resetFilters());
  const histSearch = $('#hist-search');
  if (histSearch) {
    let t = null;
    histSearch.addEventListener('input', () => {
      clearTimeout(t);
      t = setTimeout(() => HistoryPage.applyFilters(), 400);
    });
  }
  const histSort = $('#hist-sort');
  if (histSort) histSort.addEventListener('change', () => HistoryPage.applyFilters());
  // Status/mode checkboxes — apply on change
  ['hist-status', 'hist-mode', 'hist-date'].forEach((name) => {
    document.addEventListener('change', (e) => {
      if (e.target.name === name) {
        // Show/hide custom date inputs
        if (e.target.name === 'hist-date' && e.target.value === 'custom') {
          $('#hist-date-from')?.classList.remove('hidden');
          $('#hist-date-to')?.classList.remove('hidden');
        } else if (e.target.name === 'hist-date' && e.target.value !== 'custom') {
          $('#hist-date-from')?.classList.add('hidden');
          $('#hist-date-to')?.classList.add('hidden');
        }
        HistoryPage.applyFilters();
      }
    });
  });
  const histDateFrom = $('#hist-date-from');
  if (histDateFrom) histDateFrom.addEventListener('change', () => HistoryPage.applyFilters());
  const histDateTo = $('#hist-date-to');
  if (histDateTo) histDateTo.addEventListener('change', () => HistoryPage.applyFilters());
  const histSelAll = $('#hist-select-all');
  if (histSelAll) {
    histSelAll.addEventListener('change', (e) => {
      const checked = e.target.checked;
      $$('.hist-check').forEach((cb) => {
        cb.checked = checked;
        if (checked) HistoryPage.selected.add(cb.dataset.id);
        else HistoryPage.selected.delete(cb.dataset.id);
      });
      HistoryPage.updateSelectionUI();
    });
  }
  const histRerun = $('#hist-rerun');
  if (histRerun) histRerun.addEventListener('click', () => HistoryPage.bulkRerun());
  const histDelete = $('#hist-delete');
  if (histDelete) histDelete.addEventListener('click', () => HistoryPage.bulkDelete());
  const histExport = $('#hist-export');
  if (histExport) histExport.addEventListener('click', () => HistoryPage.exportCsv());
  const histPrev = $('#hist-prev');
  if (histPrev) histPrev.addEventListener('click', () => { HistoryPage.page = Math.max(0, HistoryPage.page - 1); HistoryPage.load(); });
  const histNext = $('#hist-next');
  if (histNext) histNext.addEventListener('click', () => { HistoryPage.page += 1; HistoryPage.load(); });
  // Auth check
  Auth.load();
  if (Store.accessToken && Store.user) {
    await afterLogin();
  } else {
    // Auto-guest on first visit (no signup needed)
    try {
      const data = await api('POST', '/api/auth/guest', null, { noAuth: true });
      Auth.setSession(data);
      await afterLogin();
    } catch (err) {
      console.warn('Auto-guest failed; showing login screen:', err);
      showAuthScreen();
    }
  }
}

document.addEventListener('DOMContentLoaded', main);

// ---------------------------------------------------------------------------
// WIZARD NAVIGATION — Sprint 3
// ---------------------------------------------------------------------------
const Wizard = {
  currentStep: 1,
  init() {
    // Bind stepper clicks
    document.addEventListener('click', (e) => {
