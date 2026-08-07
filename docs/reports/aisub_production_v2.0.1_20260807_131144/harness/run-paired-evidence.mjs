#!/usr/bin/env node
/**
 * AiSub Studio paired Browser UI + API evidence runner.
 *
 * Required/primary environment variables:
 *   BASE_URL, REPORT_DIR, TEST_MEDIA, TEST_MODEL, TEST_LANGUAGE,
 *   EXPECT_MEDIA_SUCCESS=0|1, HEADLESS=0|1
 *
 * The runner intentionally keeps credentials and bearer tokens only inside the
 * ephemeral browser context.  Evidence JSON is redacted twice (in-page and in
 * Node) before it is written.
 */
import { chromium } from 'playwright';
import { createHash, randomBytes } from 'node:crypto';
import { existsSync, mkdirSync, readFileSync, readdirSync, statSync, writeFileSync } from 'node:fs';
import { basename, join, relative, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { deflateSync } from 'node:zlib';

const STAGES = [
  '01_open_page',
  '02_input_ready',
  '03_click_generate',
  '04_result_state',
  '05_audio_ready_or_error',
];
const TERMINAL = new Set(['done', 'error', 'cancelled']);
const RUN_ID = `${new Date().toISOString().replace(/[-:.]/g, '').replace('Z', 'Z')}_${randomBytes(3).toString('hex')}`;

function envBool(name, fallback = false) {
  const raw = String(process.env[name] ?? '').trim().toLowerCase();
  if (!raw) return fallback;
  if (['1', 'true', 'yes', 'on'].includes(raw)) return true;
  if (['0', 'false', 'no', 'off'].includes(raw)) return false;
  throw new Error(`${name} must be 0/1 or true/false`);
}

const CONFIG = {
  baseUrl: String(process.env.BASE_URL || 'http://127.0.0.1:55511').replace(/\/+$/, ''),
  reportDir: resolve(process.env.REPORT_DIR || join('output', 'playwright', `aisub_${RUN_ID}`)),
  testMedia: resolve(process.env.TEST_MEDIA || join('data', 'test-fixtures', 'aisub-e2e-en.mp4')),
  testModel: String(process.env.TEST_MODEL || '').trim().toLowerCase(),
  testLanguage: String(process.env.TEST_LANGUAGE || '').trim().toLowerCase(),
  expectMediaSuccess: envBool('EXPECT_MEDIA_SUCCESS', false),
  headless: envBool('HEADLESS', true),
  pollTimeoutMs: Math.max(15, Number(process.env.POLL_TIMEOUT_SEC || 600)) * 1000,
};

const DIRS = {
  screenshots: join(CONFIG.reportDir, 'screenshots'),
  api: join(CONFIG.reportDir, 'api'),
  pairs: join(CONFIG.reportDir, 'pairs'),
  logs: join(CONFIG.reportDir, 'logs'),
  harness: join(CONFIG.reportDir, 'harness'),
};
for (const dir of [CONFIG.reportDir, ...Object.values(DIRS)]) mkdirSync(dir, { recursive: true });

const isoNow = () => new Date().toISOString();
const shaText = (value) => createHash('sha256').update(String(value), 'utf8').digest('hex');
const shaFile = (file) => createHash('sha256').update(readFileSync(file)).digest('hex');
const rel = (file) => relative(CONFIG.reportDir, file).replaceAll('\\', '/');
const safeJson = (value) => JSON.stringify(value, null, 2) + '\n';
const RUNNER_FILE = fileURLToPath(import.meta.url);
const RUNNER_SHA256 = shaFile(RUNNER_FILE);
writeFileSync(join(DIRS.harness, 'run-paired-evidence.mjs'), readFileSync(RUNNER_FILE));

function atomicJson(file, value) {
  writeFileSync(file, safeJson(value), 'utf8');
}

const SENSITIVE_KEY = /(^|_)(authorization|cookie|set_cookie|password|passwd|secret|access_token|refresh_token|api_token|x_ai_token|token)($|_)/i;
const JWT_RE = /\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b/g;
const BEARER_RE = /Bearer\s+[A-Za-z0-9._~+/=-]{12,}/gi;

function redactText(value) {
  return String(value)
    .replace(BEARER_RE, 'Bearer [REDACTED]')
    .replace(JWT_RE, '[REDACTED_JWT]')
    .replace(/("(?:access_token|refresh_token|password|secret)"\s*:\s*")[^"]*(")/gi, '$1[REDACTED]$2');
}

function redact(value, key = '') {
  if (SENSITIVE_KEY.test(String(key).replaceAll('-', '_'))) return '[REDACTED]';
  if (Array.isArray(value)) return value.map((item) => redact(item));
  if (value && typeof value === 'object') {
    const out = {};
    for (const [childKey, childValue] of Object.entries(value)) out[childKey] = redact(childValue, childKey);
    return out;
  }
  return typeof value === 'string' ? redactText(value) : value;
}

function hasSecretLeak(value) {
  const text = typeof value === 'string' ? value : JSON.stringify(value);
  JWT_RE.lastIndex = 0;
  return /Bearer\s+(?!\[REDACTED\])[A-Za-z0-9._~+/=-]{12,}/i.test(text)
    || JWT_RE.test(text)
    || /"(?:access_token|refresh_token|password|secret)"\s*:\s*"(?!\[REDACTED\])[^\"]+"/i.test(text);
}

function findInternalPathLeaks(value) {
  const text = typeof value === 'string' ? value : JSON.stringify(value);
  const patterns = [
    /\b[A-Za-z]:(?:\\\\|\\|\/)[^"\r\n]*/g,
    /\/(?:home|opt|root|srv|tmp|etc|var|usr)(?:\/[^\s"'<>]*)?/g,
  ];
  const matches = patterns.flatMap((pattern) => [...text.matchAll(pattern)].map((match) => match[0]));
  return [...new Set(matches)].slice(0, 20);
}

function pngChunk(type, data) {
  const typeBuffer = Buffer.from(type, 'ascii');
  const length = Buffer.alloc(4); length.writeUInt32BE(data.length);
  const crcInput = Buffer.concat([typeBuffer, data]);
  let crc = 0xffffffff;
  for (const byte of crcInput) {
    crc ^= byte;
    for (let bit = 0; bit < 8; bit += 1) crc = (crc >>> 1) ^ (0xedb88320 & -(crc & 1));
  }
  const crcBuffer = Buffer.alloc(4); crcBuffer.writeUInt32BE((crc ^ 0xffffffff) >>> 0);
  return Buffer.concat([length, typeBuffer, data, crcBuffer]);
}

function writeSyntheticPng(file, width = 1280, height = 720) {
  const signature = Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]);
  const ihdr = Buffer.alloc(13);
  ihdr.writeUInt32BE(width, 0); ihdr.writeUInt32BE(height, 4);
  ihdr[8] = 8; ihdr[9] = 2;
  const row = Buffer.concat([Buffer.from([0]), Buffer.alloc(width * 3, 40)]);
  const raw = Buffer.concat(Array.from({ length: height }, () => row));
  writeFileSync(file, Buffer.concat([
    signature,
    pngChunk('IHDR', ihdr),
    pngChunk('IDAT', deflateSync(raw)),
    pngChunk('IEND', Buffer.alloc(0)),
  ]));
}

const FETCH_HOOK = String.raw`(() => {
  const state = { records: [], pending: 0, sequence: 0 };
  Object.defineProperty(window, '__AISUB_PW_EVIDENCE__', { value: state, configurable: false });
  const originalFetch = window.fetch.bind(window);
  const sensitive = /(^|_)(authorization|cookie|set_cookie|password|passwd|secret|access_token|refresh_token|api_token|x_ai_token|token)($|_)/i;
  const scrubText = (value) => String(value || '')
    .replace(/Bearer\s+[A-Za-z0-9._~+/=-]{12,}/gi, 'Bearer [REDACTED]')
    .replace(/\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b/g, '[REDACTED_JWT]');
  const scrub = (value, key = '') => {
    if (sensitive.test(String(key).replaceAll('-', '_'))) return '[REDACTED]';
    if (Array.isArray(value)) return value.map((item) => scrub(item));
    if (value && typeof value === 'object') {
      const output = {};
      for (const [childKey, childValue] of Object.entries(value)) output[childKey] = scrub(childValue, childKey);
      return output;
    }
    return typeof value === 'string' ? scrubText(value) : value;
  };
  const headers = (source) => {
    const output = {};
    for (const [key, value] of source.entries()) {
      if (sensitive.test(key.replaceAll('-', '_'))) continue;
      output[key.toLowerCase()] = scrubText(value);
    }
    return output;
  };
  const parseBody = async (message, contentType) => {
    if (!message || !contentType.includes('application/json')) return { kind: message ? 'binary_or_unrecorded' : 'none' };
    try {
      const text = await message.clone().text();
      if (text.length > 262144) return { kind: 'json_too_large', bytes: text.length };
      return scrub(JSON.parse(text));
    } catch (error) {
      return { kind: 'unreadable_json', error: scrubText(error?.message) };
    }
  };
  window.fetch = async (input, init = undefined) => {
    const request = new Request(input, init);
    const url = new URL(request.url, location.href);
    const started = performance.now();
    const startedAt = new Date().toISOString();
    const sequence = ++state.sequence;
    const requestId = request.headers.get('x-request-id') || null;
    const requestBody = await parseBody(request, request.headers.get('content-type') || '');
    state.pending += 1;
    try {
      const response = await originalFetch(request);
      const responseBody = await parseBody(response, response.headers.get('content-type') || '');
      const ended = performance.now();
      state.records.push({
        sequence,
        request: {
          method: request.method,
          path: url.pathname,
          query: url.search,
          request_id: requestId,
          headers: headers(request.headers),
          body: requestBody,
        },
        response: {
          status: response.status,
          ok: response.ok,
          response_request_id: response.headers.get('x-request-id') || null,
          headers: headers(response.headers),
          body: responseBody,
        },
        timing: {
          started_at: startedAt,
          ended_at: new Date().toISOString(),
          duration_ms: Math.round((ended - started) * 1000) / 1000,
        },
      });
      return response;
    } catch (error) {
      const ended = performance.now();
      state.records.push({
        sequence,
        request: { method: request.method, path: url.pathname, query: url.search, request_id: requestId, headers: headers(request.headers), body: requestBody },
        response: { status: 0, ok: false, response_request_id: null, headers: {}, body: { error: scrubText(error?.message) } },
        timing: { started_at: startedAt, ended_at: new Date().toISOString(), duration_ms: Math.round((ended - started) * 1000) / 1000 },
      });
      throw error;
    } finally {
      state.pending -= 1;
    }
  };
})();`;

class PairCase {
  constructor(id, mode, textHash) {
    this.id = id;
    this.pairId = `${RUN_ID}__${id}`;
    this.mode = mode;
    this.textHash = textHash;
    this.startedAt = '';
    this.finishedAt = '';
    this.apiStart = 0;
    this.records = [];
    this.screens = [];
    this.checks = [];
    this.errors = [];
    this.observed = {};
    this.finalized = false;
    this.verdict = 'FAIL';
    this.attempts = [];
  }

  check(name, passed, expected, actual, critical = true) {
    this.checks.push({ name, passed: Boolean(passed), critical, expected: redact(expected), actual: redact(actual) });
    return Boolean(passed);
  }

  fail(classification, rootCause, correctivePlan) {
    this.errors.push({ classification, root_cause: redactText(rootCause), corrective_plan: redactText(correctivePlan) });
  }
}

const mediaExists = existsSync(CONFIG.testMedia) && statSync(CONFIG.testMedia).isFile();
const mediaMeta = mediaExists
  ? { filename: basename(CONFIG.testMedia), size: statSync(CONFIG.testMedia).size, sha256: shaFile(CONFIG.testMedia) }
  : { filename: basename(CONFIG.testMedia), size: 0, sha256: shaText(`missing:${basename(CONFIG.testMedia)}`) };
const credentialEmail = `evidence-${RUN_ID.toLowerCase().replace(/[^a-z0-9]/g, '')}@example.com`;
const credentialPassword = `Aa1!${randomBytes(24).toString('base64url')}`;
const cases = [
  new PairCase('tc01_auth_register', 'auth_register', shaText(`register|${credentialEmail.toLowerCase()}`)),
  new PairCase('tc02_subtitle', 'subtitle', shaText(`subtitle|${mediaMeta.sha256}|${mediaMeta.size}`)),
  new PairCase('tc03_normalize', 'normalize', shaText(`normalize|${mediaMeta.sha256}|${mediaMeta.size}`)),
  new PairCase('tc04_mobile_security', 'mobile_security', shaText('mobile|guest=false|gallery=false|webhooks=false')),
];

const browserLog = [];
const log = (level, message) => browserLog.push(`${isoNow()} [${level}] ${redactText(message)}`);
const expectedConsole404Paths = new Set();
const filteredConsole404Paths = [];
const globalChecks = [];

function upsertGlobalCheck(name, passed, expected, actual) {
  const check = { name, passed: Boolean(passed), critical: true, expected: redact(expected), actual: redact(actual) };
  const index = globalChecks.findIndex((item) => item.name === name);
  if (index >= 0) globalChecks[index] = check;
  else globalChecks.push(check);
  return check.passed;
}

async function evidenceCount(page) {
  return page.evaluate(() => window.__AISUB_PW_EVIDENCE__?.records?.length || 0);
}

async function evidenceSlice(page, start) {
  return redact(await page.evaluate((index) => window.__AISUB_PW_EVIDENCE__?.records?.slice(index) || [], start));
}

async function waitApiIdle(page, timeout = 10000) {
  try {
    await page.waitForFunction(() => (window.__AISUB_PW_EVIDENCE__?.pending || 0) === 0, null, { timeout });
    await page.waitForTimeout(100);
  } catch { /* finalizer still records in-flight evidence as a failed pair */ }
}

async function waitForApi(page, start, method, apiPath, timeout = 60000) {
  await page.waitForFunction(
    ({ index, wantedMethod, wantedPath }) => (window.__AISUB_PW_EVIDENCE__?.records || [])
      .slice(index)
      .some((entry) => entry.request?.method === wantedMethod && entry.request?.path === wantedPath),
    { index: start, wantedMethod: method, wantedPath: apiPath },
    { timeout },
  );
  const found = await page.evaluate(
    ({ index, wantedMethod, wantedPath }) => (window.__AISUB_PW_EVIDENCE__?.records || [])
      .slice(index)
      .filter((entry) => entry.request?.method === wantedMethod && entry.request?.path === wantedPath)
      .at(-1),
    { index: start, wantedMethod: method, wantedPath: apiPath },
  );
  return redact(found);
}

async function waitForTerminal(page, start, jobId, timeout = CONFIG.pollTimeoutMs) {
  const wantedPath = `/api/jobs/${jobId}`;
  const deadline = Date.now() + timeout;
  while (Date.now() < deadline) {
    const records = await evidenceSlice(page, start);
    const candidate = records.filter((entry) => entry.request?.method === 'GET' && entry.request?.path === wantedPath).at(-1);
    const status = candidate?.response?.body?.status;
    if (TERMINAL.has(status)) return { status, record: candidate };
    await page.waitForTimeout(1000);
  }
  throw new Error(`job_terminal_timeout:${jobId}`);
}

async function waitForRenderedCompareMedia(page, timeout = 60000) {
  await page.waitForSelector('#jd-compare-panel', { state: 'visible', timeout });
  await page.waitForFunction(() => {
    const videos = [...document.querySelectorAll('#jd-compare-view video')];
    return videos.length === 2 && videos.every((video) => (
      Boolean(video.src) && video.readyState >= 2 && Number.isFinite(video.duration) && video.duration > 0
    ));
  }, null, { timeout });
  await page.evaluate(async () => {
    const videos = [...document.querySelectorAll('#jd-compare-view video')];
    await Promise.all(videos.map((video) => new Promise((resolve, reject) => {
      const target = Math.min(3, Math.max(0.25, video.duration / 3));
      const timer = setTimeout(() => reject(new Error('compare_media_seek_timeout')), 15000);
      const finish = () => { clearTimeout(timer); resolve(); };
      video.addEventListener('seeked', finish, { once: true });
      video.currentTime = target;
      if (Math.abs(video.currentTime - target) < 0.05 && video.readyState >= 2) finish();
    })));
  });
  return page.evaluate(() => [...document.querySelectorAll('#jd-compare-view video')].map((video) => ({
    ready_state: video.readyState,
    duration: video.duration,
    current_time: video.currentTime,
    video_width: video.videoWidth,
    video_height: video.videoHeight,
  })));
}

async function waitForRenderedVideo(page, panelSelector, videoSelector, timeout = 60000) {
  await page.waitForSelector(panelSelector, { state: 'visible', timeout });
  await page.waitForFunction((selector) => {
    const video = document.querySelector(selector);
    return Boolean(video?.src) && video.readyState >= 2
      && Number.isFinite(video.duration) && video.duration > 0
      && video.videoWidth > 0 && video.videoHeight > 0;
  }, videoSelector, { timeout });
  await page.evaluate(async (selector) => {
    const video = document.querySelector(selector);
    const target = Math.min(3, Math.max(0.25, video.duration / 3));
    if (Math.abs(video.currentTime - target) < 0.05) return;
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(new Error('media_seek_timeout')), 15000);
      const finish = () => { clearTimeout(timer); resolve(); };
      video.addEventListener('seeked', finish, { once: true });
      video.currentTime = target;
    });
  }, videoSelector);
  return page.evaluate((selector) => {
    const video = document.querySelector(selector);
    return {
      ready_state: video.readyState,
      duration: video.duration,
      current_time: video.currentTime,
      video_width: video.videoWidth,
      video_height: video.videoHeight,
    };
  }, videoSelector);
}

async function exerciseVideoPlayback(page, videoSelector, timeout = 15000) {
  return page.evaluate(async ({ selector, timeoutMs }) => {
    const video = document.querySelector(selector);
    if (!video) throw new Error(`media_element_missing:${selector}`);
    const previousMuted = video.muted;
    video.muted = true;
    const before = video.currentTime;
    await video.play();
    const deadline = Date.now() + timeoutMs;
    while (video.currentTime <= before + 0.2 && Date.now() < deadline) {
      await new Promise((resolve) => setTimeout(resolve, 100));
    }
    video.pause();
    const afterPlayback = video.currentTime;
    const target = Math.min(
      Math.max(0.25, video.duration - 0.1),
      Math.max(afterPlayback + 0.75, video.duration * 0.68),
    );
    if (target > afterPlayback + 0.05) {
      await new Promise((resolve, reject) => {
        const timer = setTimeout(() => reject(new Error('playback_proof_seek_timeout')), timeoutMs);
        const finish = () => { clearTimeout(timer); resolve(); };
        video.addEventListener('seeked', finish, { once: true });
        video.currentTime = target;
      });
    }
    video.muted = previousMuted;
    return {
      before,
      after_playback: afterPlayback,
      final_time: video.currentTime,
      advanced_seconds: afterPlayback - before,
      paused: video.paused,
      ready_state: video.readyState,
      duration: video.duration,
      video_width: video.videoWidth,
      video_height: video.videoHeight,
    };
  }, { selector: videoSelector, timeoutMs: timeout });
}

async function capture(pair, page, stageIndex, semantic = true) {
  const stage = STAGES[stageIndex];
  if (pair.screens.some((item) => item.stage === stage)) return;
  const file = join(DIRS.screenshots, `${pair.pairId}__${stage}.png`);
  let source = semantic ? 'browser_viewport' : 'browser_fallback';
  try {
    if (!page || page.isClosed()) throw new Error('page_unavailable');
    await page.screenshot({ path: file, fullPage: false, animations: 'disabled' });
  } catch (error) {
    writeSyntheticPng(file);
    source = 'synthetic_failure_placeholder';
    semantic = false;
    pair.fail('runtime', `screenshot ${stage} failed: ${error.message}`, 'Restore browser runtime and rerun the testcase.');
  }
  pair.screens.push({ stage, file: rel(file), source, semantic, sha256: shaFile(file), size: statSync(file).size });
}

async function fillMissingScreens(pair, page) {
  for (let index = 0; index < STAGES.length; index += 1) {
    if (!pair.screens.some((item) => item.stage === STAGES[index])) await capture(pair, page, index, false);
  }
}

function recordsFor(pair, method, apiPath) {
  return pair.records.filter((entry) => entry.request?.method === method && entry.request?.path === apiPath);
}

function responseStatus(pair, method, apiPath) {
  return recordsFor(pair, method, apiPath).at(-1)?.response?.status;
}

async function writePairEvidence(pair, page) {
  if (pair.finalized) return;
  await waitApiIdle(page);
  try { pair.records = page && !page.isClosed() ? await evidenceSlice(page, pair.apiStart) : []; }
  catch (error) {
    pair.records = [];
    pair.fail('test_harness', `API evidence extraction failed: ${error.message}`, 'Inspect browser instrumentation and rerun.');
  }
  await fillMissingScreens(pair, page);

  const meta = {
    schema_version: 1,
    pair_id: pair.pairId,
    canonical_mode: pair.mode,
    canonical_text_sha256: pair.textHash,
    evidence_runner_sha256: RUNNER_SHA256,
  };
  const requestFile = join(DIRS.api, `${pair.pairId}__request.json`);
  const responseFile = join(DIRS.api, `${pair.pairId}__response.json`);
  const timingFile = join(DIRS.api, `${pair.pairId}__timing.json`);
  const requests = pair.records.map((entry) => ({ sequence: entry.sequence, ...entry.request }));
  const responses = pair.records.map((entry) => ({ sequence: entry.sequence, request_id: entry.request?.request_id || null, ...entry.response }));
  const timings = pair.records.map((entry) => ({ sequence: entry.sequence, request_id: entry.request?.request_id || null, ...entry.timing }));
  atomicJson(requestFile, { ...meta, requests });
  atomicJson(responseFile, { ...meta, responses });
  atomicJson(timingFile, { ...meta, timings });
  const writtenEvidence = [requestFile, responseFile, timingFile]
    .map((file) => JSON.parse(readFileSync(file, 'utf8')));

  const requiredNames = STAGES.map((stage) => `${pair.pairId}__${stage}.png`);
  pair.check('screenshot_count_exactly_five', pair.screens.length === 5, 5, pair.screens.length);
  pair.check('screenshot_names_complete', requiredNames.every((name) => existsSync(join(DIRS.screenshots, name))), requiredNames, pair.screens.map((item) => basename(item.file)));
  pair.check('screenshots_are_semantic_browser_viewports', pair.screens.every((item) => item.semantic && item.source === 'browser_viewport'), true, pair.screens.map((item) => ({ stage: item.stage, source: item.source, semantic: item.semantic })));
  pair.check(
    'result_and_final_screens_differ',
    pair.screens[3]?.sha256 !== pair.screens[4]?.sha256,
    'different rendered states',
    { result: pair.screens[3]?.sha256, final: pair.screens[4]?.sha256 },
  );
  pair.check('api_triplet_exists', [requestFile, responseFile, timingFile].every(existsSync), true, [requestFile, responseFile, timingFile].map(existsSync));
  pair.check('api_interactions_present', pair.records.length > 0, '>0', pair.records.length);
  pair.check('request_response_count_match', requests.length === responses.length && responses.length === timings.length, requests.length, { responses: responses.length, timings: timings.length });
  const requestIds = pair.records.map((entry) => ({
    request_id: entry.request?.request_id || null,
    response_request_id: entry.response?.response_request_id || null,
    match: Boolean(entry.request?.request_id) && entry.request?.request_id === entry.response?.response_request_id,
  }));
  pair.check('echoed_x_request_id_match', requestIds.length > 0 && requestIds.every((item) => item.match), true, requestIds);
  pair.check('canonical_mode_consistency', writtenEvidence.every((item) => item.canonical_mode === pair.mode), pair.mode, writtenEvidence.map((item) => item.canonical_mode));
  pair.check('canonical_text_hash_consistency', writtenEvidence.every((item) => item.canonical_text_sha256 === pair.textHash), pair.textHash, writtenEvidence.map((item) => item.canonical_text_sha256));
  const secretScanPass = !hasSecretLeak(readFileSync(requestFile, 'utf8'))
    && !hasSecretLeak(readFileSync(responseFile, 'utf8'))
    && !hasSecretLeak(readFileSync(timingFile, 'utf8'));
  pair.check('secret_scan_pass', secretScanPass, true, secretScanPass);
  const internalPathLeaks = [requestFile, responseFile, timingFile]
    .flatMap((file) => findInternalPathLeaks(readFileSync(file, 'utf8'))
      .map((match) => ({ file: rel(file), match })));
  pair.check('internal_path_scan_pass', internalPathLeaks.length === 0, [], internalPathLeaks);

  if (!pair.errors.length) {
    const failed = pair.checks.find((check) => check.critical && !check.passed);
    if (failed) pair.fail('code', `Acceptance check failed: ${failed.name}`, `Correct ${failed.name} and rerun this paired testcase.`);
  }
  const failedCriticalChecks = pair.checks.filter((check) => check.critical && !check.passed).length;
  const criticalFailures = Math.max(failedCriticalChecks, pair.errors.length);
  pair.verdict = criticalFailures === 0 ? 'PASS' : 'FAIL';
  pair.finishedAt = isoNow();
  pair.attempts.push({ attempt: 1, started_at: pair.startedAt, finished_at: pair.finishedAt, verdict: pair.verdict, errors: pair.errors });

  const artifactFiles = [
    ...pair.screens.map((item) => join(CONFIG.reportDir, item.file)),
    requestFile, responseFile, timingFile,
  ];
  const binding = {
    schema_version: 1,
    pair_id: pair.pairId,
    testcase: pair.id,
    canonical_mode: pair.mode,
    canonical_text_sha256: pair.textHash,
    evidence_runner_sha256: RUNNER_SHA256,
    test_media: mediaMeta,
    screenshots: pair.screens,
    api: {
      request: { file: rel(requestFile), sha256: shaFile(requestFile), size: statSync(requestFile).size },
      response: { file: rel(responseFile), sha256: shaFile(responseFile), size: statSync(responseFile).size },
      timing: { file: rel(timingFile), sha256: shaFile(timingFile), size: statSync(timingFile).size },
    },
    file_sha256: artifactFiles.map((file) => ({ file: rel(file), sha256: shaFile(file), size: statSync(file).size })),
    request_id_checks: requestIds,
    consistency: {
      screenshot_count: pair.screens.length === 5,
      request_id_match: requestIds.length > 0 && requestIds.every((item) => item.match),
      mode_match: true,
      text_hash_match: true,
      secret_scan_pass: secretScanPass,
      internal_path_scan_pass: internalPathLeaks.length === 0,
    },
    checks_passed: pair.checks.filter((check) => check.passed).length,
    checks_total: pair.checks.length,
    critical_errors: criticalFailures,
    checks: pair.checks,
    observed: redact(pair.observed),
    attempt_history: pair.attempts,
    rca: pair.errors,
    verdict: pair.verdict,
  };
  const bindingFile = join(DIRS.pairs, `${pair.pairId}__binding.json`);
  atomicJson(bindingFile, binding);
  pair.bindingFile = bindingFile;
  pair.finalized = true;
}

async function runPair(pair, page, flow) {
  pair.startedAt = isoNow();
  pair.apiStart = await evidenceCount(page);
  try {
    await flow(pair, page);
  } catch (error) {
    const message = redactText(error?.stack || error?.message || error);
    const classification = /ENOENT|missing|must be/i.test(message) ? 'config'
      : /timeout/i.test(message) ? 'runtime' : 'code';
    pair.fail(classification, message, 'Apply the smallest safe correction and rerun this testcase.');
    log('ERROR', `${pair.id}: ${message}`);
  } finally {
    await writePairEvidence(pair, page);
  }
}

async function gotoHash(page, hash, visibleSelector) {
  await page.evaluate((target) => { window.location.hash = target; }, hash);
  await page.waitForSelector(visibleSelector, { state: 'visible', timeout: 30000 });
}

async function advanceSubtitleWizard(page) {
  for (let step = 1; step <= 6; step += 1) {
    const button = page.locator(`.wizard-next[data-from="${step}"]`);
    if (!(await button.count())) continue;
    await button.waitFor({ state: 'visible', timeout: 10000 });
    if (step === 4 && CONFIG.testLanguage) {
      await page.locator('#opt-language').selectOption(CONFIG.testLanguage);
      await page.waitForFunction(
        (language) => document.querySelector('#opt-language')?.value === language,
        CONFIG.testLanguage,
        { timeout: 30000 },
      );
    }
    if (step === 5 && CONFIG.testModel) {
      const modelRadio = page.locator(`input[name="opt-model-radio"][value="${CONFIG.testModel}"]`);
      await page.locator('label.model-card').filter({ has: modelRadio }).click({ timeout: 30000 });
      await page.waitForFunction(
        (model) => document.querySelector('#opt-model')?.value === model,
        CONFIG.testModel,
        { timeout: 30000 },
      );
    }
    await page.waitForFunction((selector) => {
      const element = document.querySelector(selector);
      return element && !element.disabled;
    }, `.wizard-next[data-from="${step}"]`, { timeout: 30000 });
    await button.click();
  }
}

async function authFlow(pair, page) {
  await page.goto(CONFIG.baseUrl, { waitUntil: 'domcontentloaded', timeout: 30000 });
  await page.waitForSelector('#auth-screen', { state: 'visible', timeout: 30000 });
  await capture(pair, page, 0);
  await page.locator('.auth-tab[data-tab="register"]').click();
  await page.locator('#auth-email').fill(credentialEmail);
  await page.locator('#auth-password').fill(credentialPassword);
  const displayName = page.locator('#auth-display-name');
  if (await displayName.count()) await displayName.fill('Evidence Runner');
  await capture(pair, page, 1);
  await page.locator('#auth-submit').click();
  await capture(pair, page, 2);
  await page.waitForSelector('#app-shell', { state: 'visible', timeout: 30000 });
  await capture(pair, page, 3);
  await page.waitForFunction(() => Boolean(document.querySelector('#user-email')?.textContent?.trim()), null, { timeout: 30000 });
  await page.waitForFunction(() => document.querySelectorAll('#toast-container .toast').length === 0, null, { timeout: 10000 });
  await capture(pair, page, 4);
  await waitApiIdle(page);
  pair.records = await evidenceSlice(page, pair.apiStart);
  pair.check('register_api_200', responseStatus(pair, 'POST', '/api/auth/register') === 200, 200, responseStatus(pair, 'POST', '/api/auth/register'));
  pair.check('authenticated_shell_visible', await page.locator('#app-shell').isVisible(), true, await page.locator('#app-shell').isVisible());
  pair.observed.authenticated = true;
}

async function subtitleFlow(pair, page) {
  if (!mediaExists) throw new Error(`TEST_MEDIA missing: ${basename(CONFIG.testMedia)}`);
  if (!(await page.locator('#app-shell').isVisible())) throw new Error('authenticated app shell is not available');
  await gotoHash(page, '#/new', '#view-new:not(.hidden)');
  await capture(pair, page, 0);
  await page.locator('#file-input').setInputFiles(CONFIG.testMedia);
  await page.waitForSelector('#upload-queue .upload-queue-row', { state: 'visible', timeout: 30000 });
  await capture(pair, page, 1);
  await advanceSubtitleWizard(page);
  await page.waitForFunction(() => {
    const button = document.querySelector('#btn-submit-job');
    return button && !button.disabled;
  }, null, { timeout: 30000 });
  await page.locator('#btn-submit-job').click();
  await capture(pair, page, 2);
  const created = await waitForApi(page, pair.apiStart, 'POST', '/api/jobs', 120000);
  const jobId = created?.response?.body?.job?.id || created?.response?.body?.job_id || created?.response?.body?.id;
  if (!jobId) throw new Error('subtitle POST /api/jobs did not return job id');
  await page.waitForURL((url) => url.hash.includes(`/jobs/${jobId}`), { timeout: 30000 });
  const terminal = await waitForTerminal(page, pair.apiStart, jobId);
  let compareMedia = [];
  let playbackProof = null;
  if (terminal.status === 'done') {
    compareMedia = await waitForRenderedCompareMedia(page);
    await page.waitForTimeout(300);
  }
  await capture(pair, page, 3);
  if (terminal.status === 'done') {
    playbackProof = {
      before: await exerciseVideoPlayback(page, '#jd-compare-before'),
      after: await exerciseVideoPlayback(page, '#jd-compare-after'),
    };
    await page.waitForTimeout(300);
  } else {
    // The final required screenshot must visibly prove the terminal error in
    // a second real UI state, rather than duplicate the detail overview.
    await gotoHash(page, '#/jobs', '#view-jobs:not(.hidden)');
    await page.waitForFunction(
      (id) => [...document.querySelectorAll('#jobs-list .job-row')]
        .some((row) => row.textContent?.includes(id.slice(0, 8)) && row.textContent?.includes('error')),
      jobId,
      { timeout: 30000 },
    );
  }
  await capture(pair, page, 4);
  await waitApiIdle(page);
  pair.records = await evidenceSlice(page, pair.apiStart);
  const chunkCalls = pair.records.filter((entry) => entry.request?.method === 'POST' && /^\/api\/uploads\/[^/]+\/chunk$/.test(entry.request?.path || ''));
  const completeCalls = pair.records.filter((entry) => entry.request?.method === 'POST' && /^\/api\/uploads\/[^/]+\/complete$/.test(entry.request?.path || ''));
  pair.check('upload_init_200', responseStatus(pair, 'POST', '/api/uploads/init') === 200, 200, responseStatus(pair, 'POST', '/api/uploads/init'));
  pair.check('upload_chunks_200', chunkCalls.length > 0 && chunkCalls.every((entry) => entry.response?.status === 200), '>=1 all 200', chunkCalls.map((entry) => entry.response?.status));
  pair.check('upload_complete_200', completeCalls.length === 1 && completeCalls[0].response?.status === 200, 'one 200', completeCalls.map((entry) => entry.response?.status));
  pair.check('post_job_200', responseStatus(pair, 'POST', '/api/jobs') === 200, 200, responseStatus(pair, 'POST', '/api/jobs'));
  const createRequest = recordsFor(pair, 'POST', '/api/jobs').at(-1);
  if (CONFIG.testModel) {
    pair.check(
      'subtitle_model_matches_test_model',
      createRequest?.request?.body?.settings?.model_name === CONFIG.testModel,
      CONFIG.testModel,
      createRequest?.request?.body?.settings?.model_name,
    );
  }
  if (CONFIG.testLanguage) {
    pair.check(
      'subtitle_language_matches_test_language',
      createRequest?.request?.body?.settings?.language === CONFIG.testLanguage,
      CONFIG.testLanguage,
      createRequest?.request?.body?.settings?.language,
    );
  }
  pair.check('terminal_status_reached', TERMINAL.has(terminal.status), [...TERMINAL], terminal.status);
  pair.check('media_success_expectation', !CONFIG.expectMediaSuccess || terminal.status === 'done', CONFIG.expectMediaSuccess ? 'done' : 'any terminal status', terminal.status);
  if (terminal.status === 'done') {
    pair.check(
      'compare_media_rendered',
      compareMedia.length === 2 && compareMedia.every((video) => video.ready_state >= 2 && video.video_width > 0 && video.video_height > 0 && video.current_time > 0),
      'two rendered videos at a non-zero frame',
      compareMedia,
    );
    pair.check(
      'compare_playback_advanced',
      [playbackProof?.before, playbackProof?.after]
        .every((proof) => proof?.advanced_seconds > 0.2 && proof?.paused === true),
      'both decoded videos advance >0.2s and pause cleanly',
      playbackProof,
    );
    const cueRecord = recordsFor(pair, 'GET', `/api/jobs/${jobId}/cues`).at(-1);
    const cues = Array.isArray(cueRecord?.response?.body?.cues) ? cueRecord.response.body.cues : [];
    const duration = Number(compareMedia[0]?.duration || 0);
    const cueText = cues.map((cue) => String(cue?.text || '').trim());
    const timingValid = cues.every((cue, index) => {
      const start = Number(cue?.start);
      const end = Number(cue?.end);
      const previousEnd = index ? Number(cues[index - 1]?.end) : 0;
      return Number.isFinite(start) && Number.isFinite(end) && start >= 0 && end > start
        && start + 0.1 >= previousEnd && (!duration || end <= duration + 1);
    });
    const densityLimit = Math.max(1, Math.ceil(duration));
    const joinedText = cueText.join(' ');
    const englishWords = joinedText.match(/\b[A-Za-z]{3,}\b/g) || [];
    const shortCueRatio = cues.length
      ? cueText.filter((text) => text.replace(/\s+/g, '').length < 4).length / cues.length
      : 1;
    const averageCueLength = cues.length
      ? cueText.reduce((sum, text) => sum + text.length, 0) / cues.length
      : 0;
    const languageLooksUsable = !CONFIG.testLanguage || CONFIG.testLanguage !== 'en'
      || (englishWords.length >= 4 && shortCueRatio <= 0.25 && averageCueLength >= 8);
    const cueQuality = cues.length > 0 && cues.length <= densityLimit
      && cueText.every((text) => text.length > 0 && !text.includes('\uFFFD'))
      && timingValid && languageLooksUsable;
    pair.check('subtitle_cues_api_200', cueRecord?.response?.status === 200, 200, cueRecord?.response?.status);
    pair.check(
      'subtitle_cues_usable',
      cueQuality,
      { nonempty: true, max_count: densityLimit, timing_valid: true, fixture_language: CONFIG.testLanguage || 'unspecified' },
      {
        count: cues.length,
        timing_valid: timingValid,
        language_looks_usable: languageLooksUsable,
        english_word_count: englishWords.length,
        short_cue_ratio: Number(shortCueRatio.toFixed(3)),
        average_cue_length: Number(averageCueLength.toFixed(3)),
        sample: cueText.slice(0, 5),
      },
    );
  }
  pair.observed = {
    job_id: jobId,
    terminal_status: terminal.status,
    model_name: createRequest?.request?.body?.settings?.model_name || null,
    language: createRequest?.request?.body?.settings?.language || null,
    compare_media: compareMedia,
    playback_proof: playbackProof,
  };
}

async function normalizeFlow(pair, page) {
  if (!mediaExists) throw new Error(`TEST_MEDIA missing: ${basename(CONFIG.testMedia)}`);
  if (!(await page.locator('#app-shell').isVisible())) throw new Error('authenticated app shell is not available');
  await gotoHash(page, '#/normalize', '#view-normalize:not(.hidden)');
  await capture(pair, page, 0);
  await page.locator('#norm-file-input').setInputFiles(CONFIG.testMedia);
  const probe = await waitForApi(page, pair.apiStart, 'POST', '/api/normalize/probe', 120000);
  if (probe?.response?.status === 200) await page.waitForSelector('#norm-probe:not(.hidden)', { state: 'visible', timeout: 30000 });
  await capture(pair, page, 1);
  await page.waitForFunction(() => !document.querySelector('#norm-preview')?.disabled, null, { timeout: 30000 });
  await page.locator('#norm-preview').click();
  const preview = await waitForApi(page, pair.apiStart, 'POST', '/api/normalize/preview', 120000);
  if (preview?.response?.status === 200) await page.waitForSelector('#norm-result video', { state: 'visible', timeout: 30000 });
  else await page.waitForSelector('#norm-result:not(.hidden)', { state: 'visible', timeout: 30000 });
  await page.waitForFunction(() => !document.querySelector('#norm-run')?.disabled, null, { timeout: 30000 });
  await page.locator('#norm-run').click();
  await capture(pair, page, 2);
  const run = await waitForApi(page, pair.apiStart, 'POST', '/api/normalize/run', 60000);
  const jobId = run?.response?.body?.job_id;
  if (!jobId) throw new Error('normalize POST /api/normalize/run did not return job id');
  await page.waitForURL((url) => url.hash.includes(`/jobs/${jobId}`), { timeout: 30000 });
  const terminal = await waitForTerminal(page, pair.apiStart, jobId);
  let outputMedia = null;
  let playbackProof = null;
  if (terminal.status === 'done') {
    outputMedia = await waitForRenderedVideo(page, '#jd-output-panel', '#jd-output-video');
    await page.waitForTimeout(300);
  }
  await capture(pair, page, 3);
  if (terminal.status === 'done') {
    playbackProof = await exerciseVideoPlayback(page, '#jd-output-video');
    await page.locator('#jd-output-video').evaluate((element) => element.scrollIntoView({ block: 'end' }));
    await page.waitForTimeout(300);
  }
  await capture(pair, page, 4);
  await waitApiIdle(page);
  pair.records = await evidenceSlice(page, pair.apiStart);
  const chunkCalls = pair.records.filter((entry) => entry.request?.method === 'POST' && /^\/api\/uploads\/[^/]+\/chunk$/.test(entry.request?.path || ''));
  const completeCalls = pair.records.filter((entry) => entry.request?.method === 'POST' && /^\/api\/uploads\/[^/]+\/complete$/.test(entry.request?.path || ''));
  pair.check('normalize_upload_init_200', responseStatus(pair, 'POST', '/api/uploads/init') === 200, 200, responseStatus(pair, 'POST', '/api/uploads/init'));
  pair.check('normalize_upload_chunks_200', chunkCalls.length > 0 && chunkCalls.every((entry) => entry.response?.status === 200), '>=1 all 200', chunkCalls.map((entry) => entry.response?.status));
  pair.check('normalize_upload_complete_200', completeCalls.length === 1 && completeCalls[0].response?.status === 200, 'one 200', completeCalls.map((entry) => entry.response?.status));
  pair.check('normalize_probe_200', responseStatus(pair, 'POST', '/api/normalize/probe') === 200, 200, responseStatus(pair, 'POST', '/api/normalize/probe'));
  pair.check('normalize_preview_200', responseStatus(pair, 'POST', '/api/normalize/preview') === 200, 200, responseStatus(pair, 'POST', '/api/normalize/preview'));
  pair.check('normalize_run_200', responseStatus(pair, 'POST', '/api/normalize/run') === 200, 200, responseStatus(pair, 'POST', '/api/normalize/run'));
  pair.check('normalize_terminal_status_reached', TERMINAL.has(terminal.status), [...TERMINAL], terminal.status);
  pair.check('normalize_media_success_expectation', !CONFIG.expectMediaSuccess || terminal.status === 'done', CONFIG.expectMediaSuccess ? 'done' : 'any terminal status', terminal.status);
  if (terminal.status === 'done') {
    const outputFetches = pair.records.filter((entry) => entry.request?.method === 'GET'
      && entry.request?.path?.startsWith(`/api/jobs/${jobId}/output/`));
    pair.check(
      'normalize_output_media_rendered',
      outputMedia?.ready_state >= 2 && outputMedia?.video_width > 0
        && outputMedia?.video_height > 0 && outputMedia?.current_time > 0,
      'rendered output video at a non-zero frame',
      outputMedia,
    );
    pair.check(
      'normalize_output_fetch_200',
      outputFetches.length > 0 && outputFetches.every((entry) => entry.response?.status === 200),
      '>=1 all 200',
      outputFetches.map((entry) => entry.response?.status),
    );
    pair.check(
      'normalize_playback_advanced',
      playbackProof?.advanced_seconds > 0.2 && playbackProof?.paused === true,
      'decoded playback advances >0.2s and pauses cleanly',
      playbackProof,
    );
  }
  pair.observed = {
    job_id: jobId,
    terminal_status: terminal.status,
    preview_status: preview?.response?.status,
    output_media: outputMedia,
    playback_proof: playbackProof,
  };
}

async function mobileSecurityFlow(pair, page) {
  if (!(await page.locator('#app-shell').isVisible())) throw new Error('authenticated app shell is not available');
  await page.setViewportSize({ width: 390, height: 844 });
  await gotoHash(page, '#/dashboard', '#view-dashboard:not(.hidden)');
  await capture(pair, page, 0);
  expectedConsole404Paths.add('/api/gallery/recent');
  expectedConsole404Paths.add('/api/me/webhooks');
  const apiResults = await page.evaluate(async () => {
    const results = [];
    for (const apiPath of ['/api/config', '/api/gallery/recent', '/api/me/webhooks']) {
      const requestId = `harness-mobile-${crypto.randomUUID()}`;
      const response = await fetch(apiPath, { headers: { 'X-Request-ID': requestId } });
      let body = null;
      try { body = await response.json(); } catch { body = null; }
      results.push({ path: apiPath, status: response.status, request_id: requestId, response_request_id: response.headers.get('x-request-id'), body });
    }
    return results;
  });
  await page.waitForTimeout(300);
  await capture(pair, page, 1);
  await page.locator('#btn-menu').click();
  await page.waitForFunction(() => document.querySelector('#btn-menu')?.getAttribute('aria-expanded') === 'true');
  await capture(pair, page, 2);
  await page.locator('a[data-route="settings"]').click();
  await page.waitForSelector('#view-settings:not(.hidden)', { state: 'visible', timeout: 30000 });
  await capture(pair, page, 3);
  const uiState = await page.evaluate(() => {
    const hiddenOrDisabled = (selector) => {
      const element = document.querySelector(selector);
      return !element || element.classList.contains('hidden') || element.disabled || getComputedStyle(element).display === 'none';
    };
    const managed = [...document.querySelectorAll('#settings-autosu .managed-defaults input, #settings-autosu .managed-defaults select, #settings-autosu .managed-defaults textarea')];
    return {
      viewport_width: innerWidth,
      guest_surface_count: document.querySelectorAll('#btn-guest, [data-route="guest"]').length,
      gallery_surface_count: document.querySelectorAll('#gallery, #gallery-section, [data-route="gallery"]').length,
      webhook_surface_count: document.querySelectorAll('#webhooks, #webhooks-section, [data-route="webhooks"]').length,
      spellfix_hidden: hiddenOrDisabled('#spellfix-toggle'),
      autosu_save_hidden_or_disabled: hiddenOrDisabled('#btn-save-autosu'),
      normalize_save_hidden_or_disabled: hiddenOrDisabled('#norm-save-defaults'),
      managed_defaults_readonly: managed.length === 0 || managed.every((element) => element.disabled || element.readOnly),
    };
  });
  await page.locator('#settings-autosu').evaluate((element) => element.scrollIntoView({ block: 'center' }));
  await page.waitForTimeout(250);
  await capture(pair, page, 4);
  const configResult = apiResults.find((item) => item.path === '/api/config');
  const galleryResult = apiResults.find((item) => item.path === '/api/gallery/recent');
  const webhookResult = apiResults.find((item) => item.path === '/api/me/webhooks');
  pair.check('mobile_viewport', uiState.viewport_width === 390, 390, uiState.viewport_width);
  pair.check('feature_flags_fail_closed', configResult?.status === 200 && configResult?.body?.guest_enabled === false && configResult?.body?.gallery_enabled === false && configResult?.body?.webhooks_enabled === false, { guest_enabled: false, gallery_enabled: false, webhooks_enabled: false }, configResult);
  pair.check('gallery_api_fail_closed', galleryResult?.status === 404, 404, galleryResult?.status);
  pair.check('webhook_api_fail_closed', webhookResult?.status === 404, 404, webhookResult?.status);
  pair.check('request_id_echo_mobile_calls', apiResults.every((item) => item.request_id === item.response_request_id), true, apiResults.map((item) => ({ path: item.path, match: item.request_id === item.response_request_id })));
  pair.check('optional_ui_surfaces_absent', uiState.guest_surface_count === 0 && uiState.gallery_surface_count === 0 && uiState.webhook_surface_count === 0, 0, uiState);
  pair.check('spellfix_hidden_without_capability', uiState.spellfix_hidden, true, uiState.spellfix_hidden);
  pair.check('non_admin_defaults_fail_closed', uiState.autosu_save_hidden_or_disabled && uiState.normalize_save_hidden_or_disabled && uiState.managed_defaults_readonly, true, uiState);
  pair.check(
    'expected_404_filter_is_path_scoped',
    filteredConsole404Paths.every((path) => ['/api/gallery/recent', '/api/me/webhooks'].includes(path)),
    'only the two explicit fail-closed endpoints may be filtered',
    filteredConsole404Paths,
  );
  pair.observed = { api: apiResults, ui: uiState };
}

function requiredArtifactNames() {
  return [
    'report.md', 'report.html', 'summary.json', 'test_matrix.json', 'artifact_manifest.json',
    'logs/browser.log', 'harness/run-paired-evidence.mjs',
    ...cases.flatMap((pair) => STAGES.map((stage) => `screenshots/${pair.pairId}__${stage}.png`)),
    ...cases.flatMap((pair) => [
      `api/${pair.pairId}__request.json`,
      `api/${pair.pairId}__response.json`,
      `api/${pair.pairId}__timing.json`,
      `pairs/${pair.pairId}__binding.json`,
    ]),
  ];
}

function artifactIntegrity() {
  const required = requiredArtifactNames();
  const missing = required.filter((name) => !existsSync(join(CONFIG.reportDir, name)));
  const empty = required.filter((name) => {
    const file = join(CONFIG.reportDir, name);
    return existsSync(file) && statSync(file).size <= 0;
  });
  const invalidJson = required.filter((name) => name.endsWith('.json')).filter((name) => {
    const file = join(CONFIG.reportDir, name);
    if (!existsSync(file) || statSync(file).size <= 0) return false;
    try { JSON.parse(readFileSync(file, 'utf8')); return false; } catch { return true; }
  });
  const bindingHashMismatches = [];
  for (const pair of cases) {
    const bindingFile = join(DIRS.pairs, `${pair.pairId}__binding.json`);
    if (!existsSync(bindingFile)) continue;
    try {
      const binding = JSON.parse(readFileSync(bindingFile, 'utf8'));
      const items = Array.isArray(binding.file_sha256) ? binding.file_sha256 : [];
      const expectedBoundFiles = [
        ...STAGES.map((stage) => `screenshots/${pair.pairId}__${stage}.png`),
        `api/${pair.pairId}__request.json`,
        `api/${pair.pairId}__response.json`,
        `api/${pair.pairId}__timing.json`,
      ];
      const actualBoundFiles = items.map((item) => String(item.file || ''));
      const exactCoverage = items.length === expectedBoundFiles.length
        && new Set(actualBoundFiles).size === expectedBoundFiles.length
        && expectedBoundFiles.every((file) => actualBoundFiles.includes(file));
      if (!exactCoverage) {
        bindingHashMismatches.push({ pair_id: pair.pairId, file: 'binding.file_sha256 exact coverage' });
      }
      for (const item of items) {
        const file = join(CONFIG.reportDir, String(item.file || ''));
        const valid = existsSync(file) && statSync(file).size === Number(item.size)
          && shaFile(file) === item.sha256;
        if (!valid) bindingHashMismatches.push({ pair_id: pair.pairId, file: String(item.file || '') });
      }
    } catch {
      bindingHashMismatches.push({ pair_id: pair.pairId, file: rel(bindingFile) });
    }
  }
  return {
    passed: missing.length === 0 && empty.length === 0
      && invalidJson.length === 0 && bindingHashMismatches.length === 0,
    missing,
    empty,
    invalid_json: invalidJson,
    binding_hash_mismatches: bindingHashMismatches,
  };
}

function reportTextFiles(directory) {
  const files = [];
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const file = join(directory, entry.name);
    if (entry.isDirectory()) files.push(...reportTextFiles(file));
    else if (/\.(?:json|md|html|log|mjs)$/i.test(entry.name)) files.push(file);
  }
  return files;
}

function scanReportBundle() {
  const secretFiles = [];
  const internalPathFiles = [];
  for (const file of reportTextFiles(CONFIG.reportDir)) {
    const content = readFileSync(file, 'utf8');
    if (hasSecretLeak(content)) secretFiles.push(rel(file));
    // The sealed harness intentionally contains path-detection regex literals;
    // its exact bytes are hashed, while runtime evidence is path-scanned.
    if (!rel(file).startsWith('harness/') && findInternalPathLeaks(content).length) {
      internalPathFiles.push(rel(file));
    }
  }
  return {
    passed: secretFiles.length === 0 && internalPathFiles.length === 0,
    credential_leak_files: [...new Set(secretFiles)],
    internal_path_files: [...new Set(internalPathFiles)],
  };
}

function writeArtifactManifest() {
  const names = requiredArtifactNames().filter((name) => name !== 'artifact_manifest.json');
  const files = names.map((name) => {
    const file = join(CONFIG.reportDir, name);
    if (!existsSync(file) || statSync(file).size <= 0) throw new Error(`artifact_manifest_missing:${name}`);
    return { file: name, size: statSync(file).size, sha256: shaFile(file) };
  });
  atomicJson(join(CONFIG.reportDir, 'artifact_manifest.json'), {
    schema_version: 1,
    run_id: RUN_ID,
    algorithm: 'sha256',
    evidence_runner_sha256: RUNNER_SHA256,
    coverage_count: files.length,
    files,
  });
}

function verifyArtifactManifest() {
  const manifestFile = join(CONFIG.reportDir, 'artifact_manifest.json');
  const expectedNames = requiredArtifactNames().filter((name) => name !== 'artifact_manifest.json');
  const failures = [];
  try {
    const manifest = JSON.parse(readFileSync(manifestFile, 'utf8'));
    const items = Array.isArray(manifest.files) ? manifest.files : [];
    const actualNames = items.map((item) => String(item.file || ''));
    const exactCoverage = items.length === expectedNames.length
      && Number(manifest.coverage_count) === expectedNames.length
      && new Set(actualNames).size === expectedNames.length
      && expectedNames.every((name) => actualNames.includes(name));
    if (!exactCoverage) failures.push('exact_coverage');
    if (manifest.evidence_runner_sha256 !== RUNNER_SHA256) failures.push('runner_sha256');
    for (const item of items) {
      const file = join(CONFIG.reportDir, String(item.file || ''));
      if (!existsSync(file) || statSync(file).size !== Number(item.size) || shaFile(file) !== item.sha256) {
        failures.push(String(item.file || 'unknown'));
      }
    }
  } catch {
    failures.push('manifest_parse');
  }
  return { passed: failures.length === 0, coverage_count: expectedNames.length, failures: [...new Set(failures)] };
}

function buildMatrix() {
  return {
    schema_version: 1,
    run_id: RUN_ID,
    generated_at: isoNow(),
    evidence_runner_sha256: RUNNER_SHA256,
    testcases: cases.map((pair) => ({
      testcase: pair.id,
      pair_id: pair.pairId,
      mode: pair.mode,
      verdict: pair.verdict,
      checks_passed: pair.checks.filter((check) => check.passed).length,
      checks_total: pair.checks.length,
      critical_errors: Math.max(
        pair.checks.filter((check) => check.critical && !check.passed).length,
        pair.errors.length,
      ),
      checks: pair.checks,
      attempt_history: pair.attempts,
      rca: pair.errors,
    })),
    global_checks: globalChecks,
  };
}

function buildSummary(fatalError = null) {
  const totalChecks = cases.reduce((sum, pair) => sum + pair.checks.length, 0) + globalChecks.length;
  const passedChecks = cases.reduce((sum, pair) => sum + pair.checks.filter((check) => check.passed).length, 0)
    + globalChecks.filter((check) => check.passed).length;
  const criticalErrors = cases.reduce((sum, pair) => sum + Math.max(
    pair.checks.filter((check) => check.critical && !check.passed).length,
    pair.errors.length,
  ), 0) + globalChecks.filter((check) => check.critical && !check.passed).length;
  const completePairs = cases.filter((pair) => pair.screens.length === 5 && pair.records.length > 0 && pair.bindingFile && existsSync(pair.bindingFile)).length;
  const consistentPairs = cases.filter((pair) => pair.checks.some((check) => check.name === 'echoed_x_request_id_match' && check.passed)
    && pair.checks.some((check) => check.name === 'canonical_text_hash_consistency' && check.passed)).length;
  const artifactGate = artifactIntegrity();
  const overallPass = !fatalError && cases.every((pair) => pair.verdict === 'PASS')
    && completePairs === cases.length && consistentPairs === cases.length
    && passedChecks === totalChecks && criticalErrors === 0 && artifactGate.passed
    && globalChecks.every((check) => check.passed);
  return {
    schema_version: 1,
    run_id: RUN_ID,
    generated_at: isoNow(),
    base_url: CONFIG.baseUrl,
    headless: CONFIG.headless,
    expect_media_success: CONFIG.expectMediaSuccess,
    test_model: CONFIG.testModel || null,
    test_language: CONFIG.testLanguage || null,
    acceptance_scope: CONFIG.expectMediaSuccess ? 'production_media' : 'local_contract',
    evidence_runner: {
      file: 'harness/run-paired-evidence.mjs',
      sha256: RUNNER_SHA256,
    },
    test_media: mediaMeta,
    verdict: overallPass
      ? (CONFIG.expectMediaSuccess ? 'PASS' : 'PASS_LOCAL_CONTRACT')
      : (fatalError ? 'BLOCKED' : 'FAIL'),
    pair_completeness_pct: Number(((completePairs / cases.length) * 100).toFixed(2)),
    pair_consistency_pct: Number(((consistentPairs / cases.length) * 100).toFixed(2)),
    checks_passed: passedChecks,
    checks_total: totalChecks,
    critical_errors: criticalErrors,
    artifact_gate: artifactGate,
    global_checks: globalChecks,
    fatal_error: fatalError ? redactText(fatalError) : null,
    testcases: cases.map((pair) => ({ testcase: pair.id, pair_id: pair.pairId, verdict: pair.verdict, observed: redact(pair.observed), rca: pair.errors })),
    attempt_history: cases.flatMap((pair) => pair.attempts.map((attempt) => ({ testcase: pair.id, ...attempt }))),
  };
}

function markdownReport(summary) {
  const rows = cases.map((pair) => `| ${pair.id} | ${pair.pairId} | ${pair.verdict} | ${pair.checks.filter((check) => check.passed).length}/${pair.checks.length} | ${pair.errors.map((error) => error.classification).join(', ') || '-'} |`).join('\n');
  const failures = cases.flatMap((pair) => pair.errors.map((error) => `- **${pair.id} / ${error.classification}**: ${error.root_cause}\n  - Corrective plan: ${error.corrective_plan}`)).join('\n') || '- None';
  const globalRows = summary.global_checks.map((check) => `| ${check.name} | ${check.passed ? 'PASS' : 'FAIL'} |`).join('\n') || '| none | PASS |';
  return `# AiSub Studio Paired UI + API Evidence\n\n- Run: \`${RUN_ID}\`\n- Base URL: \`${CONFIG.baseUrl}\`\n- Verdict: **${summary.verdict}**\n- Pair completeness: **${summary.pair_completeness_pct}%**\n- Pair consistency: **${summary.pair_consistency_pct}%**\n- Checks: **${summary.checks_passed}/${summary.checks_total}**\n- Critical errors: **${summary.critical_errors}**\n- Media: \`${mediaMeta.filename}\` (${mediaMeta.size} bytes, SHA256 \`${mediaMeta.sha256}\`)\n\n## Test matrix\n\n| Testcase | pair_id | Verdict | Checks | RCA |\n|---|---|---:|---:|---|\n${rows}\n\n## Global gates\n\n| Gate | Verdict |\n|---|---:|\n${globalRows}\n\n## RCA and corrective plan\n\n${failures}\n\n## Artifact gate\n\n- Gate passed: **${summary.artifact_gate.passed}**\n- Missing: ${summary.artifact_gate.missing.length ? summary.artifact_gate.missing.join(', ') : 'none'}\n- Empty: ${summary.artifact_gate.empty.length ? summary.artifact_gate.empty.join(', ') : 'none'}\n- Invalid JSON: ${summary.artifact_gate.invalid_json.length ? summary.artifact_gate.invalid_json.join(', ') : 'none'}\n- Binding hash mismatches: ${summary.artifact_gate.binding_hash_mismatches.length}\n\nTokens, passwords, cookies, and Authorization headers are redacted and are never written to this report bundle.\n`;
}

function htmlEscape(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[char]));
}

function htmlReport(summary) {
  const sections = cases.map((pair) => `<section><h2>${htmlEscape(pair.id)} — ${pair.verdict}</h2><p><code>${htmlEscape(pair.pairId)}</code> · checks ${pair.checks.filter((check) => check.passed).length}/${pair.checks.length}</p><div class="shots">${pair.screens.map((item) => `<figure><img src="${htmlEscape(item.file)}" alt="${htmlEscape(item.stage)}"><figcaption>${htmlEscape(item.stage)} · ${htmlEscape(item.source)}</figcaption></figure>`).join('')}</div><pre>${htmlEscape(JSON.stringify(pair.errors, null, 2))}</pre></section>`).join('');
  return `<!doctype html><html lang="th"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>AiSub Evidence ${htmlEscape(RUN_ID)}</title><style>body{font:15px system-ui;background:#10131a;color:#eef2ff;margin:0 auto;max-width:1400px;padding:24px}header,section{background:#191f2b;border:1px solid #30394d;border-radius:12px;padding:18px;margin:14px 0}.pass{color:#4ade80}.fail{color:#fb7185}.shots{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:10px}.shots img{width:100%;border:1px solid #44506a;border-radius:8px}code,pre{white-space:pre-wrap;word-break:break-word}figure{margin:0}figcaption{font-size:12px;color:#aab5ca}</style></head><body><header><h1>AiSub Studio Paired Evidence</h1><p class="${summary.verdict === 'PASS' ? 'pass' : 'fail'}">${htmlEscape(summary.verdict)} · completeness ${summary.pair_completeness_pct}% · consistency ${summary.pair_consistency_pct}% · checks ${summary.checks_passed}/${summary.checks_total}</p><p>${htmlEscape(CONFIG.baseUrl)} · media ${htmlEscape(mediaMeta.filename)} · SHA256 <code>${mediaMeta.sha256}</code></p></header>${sections}</body></html>`;
}

function writeReports(fatalError = null) {
  const matrixFile = join(CONFIG.reportDir, 'test_matrix.json');
  const summaryFile = join(CONFIG.reportDir, 'summary.json');
  const mdFile = join(CONFIG.reportDir, 'report.md');
  const htmlFile = join(CONFIG.reportDir, 'report.html');
  const persist = () => {
    atomicJson(matrixFile, buildMatrix());
    // First write creates root artifacts; the second evaluates their integrity.
    let summary = buildSummary(fatalError);
    atomicJson(summaryFile, summary);
    writeFileSync(mdFile, markdownReport(summary), 'utf8');
    writeFileSync(htmlFile, htmlReport(summary), 'utf8');
    summary = buildSummary(fatalError);
    atomicJson(summaryFile, summary);
    writeFileSync(mdFile, markdownReport(summary), 'utf8');
    writeFileSync(htmlFile, htmlReport(summary), 'utf8');
    return summary;
  };

  persist();
  for (let round = 0; round < 2; round += 1) {
    writeArtifactManifest();
    const bundleScan = scanReportBundle();
    const manifestCheck = verifyArtifactManifest();
    upsertGlobalCheck(
      'bundle_wide_secret_and_internal_path_scan',
      bundleScan.passed,
      { credential_leak_files: [], internal_path_files: [] },
      { credential_leak_files: bundleScan.credential_leak_files, internal_path_files: bundleScan.internal_path_files },
    );
    upsertGlobalCheck(
      'artifact_manifest_exact_hash_coverage',
      manifestCheck.passed,
      { failures: [], coverage_count: manifestCheck.coverage_count },
      { failures: manifestCheck.failures, coverage_count: manifestCheck.coverage_count },
    );
    persist();
  }

  // Seal the artifacts after the last report rewrite, then verify the exact
  // final bytes. The manifest hashes every required file except itself.
  writeArtifactManifest();
  const finalBundleScan = scanReportBundle();
  const finalManifestCheck = verifyArtifactManifest();
  if (!finalBundleScan.passed || !finalManifestCheck.passed) {
    upsertGlobalCheck(
      'bundle_wide_secret_and_internal_path_scan',
      finalBundleScan.passed,
      { credential_leak_files: [], internal_path_files: [] },
      { credential_leak_files: finalBundleScan.credential_leak_files, internal_path_files: finalBundleScan.internal_path_files },
    );
    upsertGlobalCheck(
      'artifact_manifest_exact_hash_coverage',
      finalManifestCheck.passed,
      { failures: [], coverage_count: finalManifestCheck.coverage_count },
      { failures: finalManifestCheck.failures, coverage_count: finalManifestCheck.coverage_count },
    );
    persist();
    writeArtifactManifest();
  }
  return JSON.parse(readFileSync(summaryFile, 'utf8'));
}

let browser = null;
let context = null;
let page = null;
let fatalError = null;

try {
  if (!/^https?:\/\//i.test(CONFIG.baseUrl)) throw new Error('BASE_URL must be http:// or https://');
  const targetHost = new URL(CONFIG.baseUrl).hostname.toLowerCase();
  const localTarget = ['127.0.0.1', 'localhost', '::1'].includes(targetHost);
  if (!localTarget && !CONFIG.expectMediaSuccess) {
    throw new Error('Non-local evidence requires EXPECT_MEDIA_SUCCESS=1');
  }
  if (CONFIG.expectMediaSuccess) {
    if (!CONFIG.baseUrl.startsWith('https://')) throw new Error('Production media acceptance requires an HTTPS BASE_URL');
    if (!CONFIG.testModel) throw new Error('Production media acceptance requires TEST_MODEL');
    if (!CONFIG.testLanguage) throw new Error('Production media acceptance requires TEST_LANGUAGE');
  }
  browser = await chromium.launch({ headless: CONFIG.headless });
  context = await browser.newContext({ viewport: { width: 1440, height: 1000 }, ignoreHTTPSErrors: false });
  await context.addInitScript({ content: FETCH_HOOK });
  page = await context.newPage();
  page.on('console', (message) => {
    const messageText = message.text();
    if (message.type() === 'error' && /\b404\b/.test(messageText)) {
      let locationPath = '';
      try { locationPath = new URL(message.location()?.url || '').pathname; } catch {}
      if (expectedConsole404Paths.has(locationPath)) {
        expectedConsole404Paths.delete(locationPath);
        filteredConsole404Paths.push(locationPath);
        log('EXPECTED_HTTP_404', `${locationPath} returned the asserted 404`);
        return;
      }
    }
    log(`CONSOLE:${message.type()}`, messageText);
  });
  page.on('pageerror', (error) => log('PAGEERROR', error.message));
  page.on('requestfailed', (request) => {
    const rawUrl = request.url();
    const failure = request.failure()?.errorText || '';
    if (rawUrl.startsWith('blob:') && request.resourceType() === 'media' && /ERR_ABORTED/i.test(failure)) {
      // Blob media is intentionally revoked when leaving a completed preview.
      // A missing/undecodable result still fails the explicit readyState,
      // dimensions, seek, and playback-advance checks before this point.
      log('EXPECTED_BLOB_LIFECYCLE_ABORT', `${request.method()} media ${failure}`);
      return;
    }
    log('REQUESTFAILED', `${request.method()} ${new URL(rawUrl).pathname} ${failure}`);
  });

  await runPair(cases[0], page, authFlow);
  await runPair(cases[1], page, subtitleFlow);
  await runPair(cases[2], page, normalizeFlow);
  await runPair(cases[3], page, mobileSecurityFlow);
} catch (error) {
  fatalError = redactText(error?.stack || error?.message || error);
  log('FATAL', fatalError);
} finally {
  for (const pair of cases) {
    if (!pair.finalized) {
      pair.startedAt ||= isoNow();
      try { pair.apiStart = page && !page.isClosed() ? await evidenceCount(page) : 0; } catch { pair.apiStart = 0; }
      pair.fail('runtime', fatalError || 'Testcase did not execute because a prior prerequisite failed.', 'Restore the prerequisite and rerun the complete evidence suite.');
      try { await writePairEvidence(pair, page); }
      catch (error) {
        log('FINALIZER', `${pair.id}: ${error.message}`);
        // Last-resort artifact creation must never be skipped.
        await fillMissingScreens(pair, null);
      }
    }
  }
  try { await context?.close(); } catch (error) { log('CLOSE', error.message); }
  try { await browser?.close(); } catch (error) { log('CLOSE', error.message); }
  writeFileSync(join(DIRS.logs, 'browser.log'), browserLog.join('\n') + '\n', 'utf8');
  const unexpectedBrowserErrors = browserLog.filter((line) => /\[(?:CONSOLE:error|PAGEERROR|REQUESTFAILED)\]/.test(line));
  upsertGlobalCheck(
    'no_unexpected_browser_errors_after_close',
    unexpectedBrowserErrors.length === 0,
    0,
    { count: unexpectedBrowserErrors.length },
  );
  const summary = writeReports(fatalError);
  process.stdout.write(`${safeJson({ report_dir: CONFIG.reportDir, verdict: summary.verdict, checks: `${summary.checks_passed}/${summary.checks_total}`, pair_completeness_pct: summary.pair_completeness_pct, pair_consistency_pct: summary.pair_consistency_pct })}`);
  if (!['PASS', 'PASS_LOCAL_CONTRACT'].includes(summary.verdict)) process.exitCode = 1;
}
