# AiSub Studio Paired UI + API Evidence

- Run: `20260807T131044677Z_1575e7`
- Base URL: `https://aisub.cutdee.com`
- Verdict: **BLOCKED**
- Pair completeness: **0%**
- Pair consistency: **0%**
- Checks: **34/51**
- Critical errors: **25**
- Media: `aisub-e2e-en.mp4` (119520 bytes, SHA256 `895f049db777a6557183b19e20e772b78f8039ea578a04825bf0436a0d421156`)

## Test matrix

| Testcase | pair_id | Verdict | Checks | RCA |
|---|---|---:|---:|---|
| tc01_auth_register | 20260807T131044677Z_1575e7__tc01_auth_register | FAIL | 8/12 | runtime, runtime, runtime, runtime, runtime, runtime |
| tc02_subtitle | 20260807T131044677Z_1575e7__tc02_subtitle | FAIL | 8/12 | runtime, runtime, runtime, runtime, runtime, runtime |
| tc03_normalize | 20260807T131044677Z_1575e7__tc03_normalize | FAIL | 8/12 | runtime, runtime, runtime, runtime, runtime, runtime |
| tc04_mobile_security | 20260807T131044677Z_1575e7__tc04_mobile_security | FAIL | 8/12 | runtime, runtime, runtime, runtime, runtime, runtime |

## Global gates

| Gate | Verdict |
|---|---:|
| no_unexpected_browser_errors_after_close | PASS |
| bundle_wide_secret_and_internal_path_scan | FAIL |
| artifact_manifest_exact_hash_coverage | PASS |

## RCA and corrective plan

- **tc01_auth_register / runtime**: Error: Non-local evidence requires EXPECT_MEDIA_SUCCESS=1
    at file:///C:/temp/autosu-studio/scripts/run-paired-evidence.mjs:1228:11
    at ModuleJob.run (node:internal/modules/esm/module_job:430:25)
    at async onImport.tracePromise.__proto__ (node:internal/modules/esm/loader:661:26)
    at async asyncRunEntryPointWithESMLoader (node:internal/modules/run_main:101:5)
  - Corrective plan: Restore the prerequisite and rerun the complete evidence suite.
- **tc01_auth_register / runtime**: screenshot 01_open_page failed: page_unavailable
  - Corrective plan: Restore browser runtime and rerun the testcase.
- **tc01_auth_register / runtime**: screenshot 02_input_ready failed: page_unavailable
  - Corrective plan: Restore browser runtime and rerun the testcase.
- **tc01_auth_register / runtime**: screenshot 03_click_generate failed: page_unavailable
  - Corrective plan: Restore browser runtime and rerun the testcase.
- **tc01_auth_register / runtime**: screenshot 04_result_state failed: page_unavailable
  - Corrective plan: Restore browser runtime and rerun the testcase.
- **tc01_auth_register / runtime**: screenshot 05_audio_ready_or_error failed: page_unavailable
  - Corrective plan: Restore browser runtime and rerun the testcase.
- **tc02_subtitle / runtime**: Error: Non-local evidence requires EXPECT_MEDIA_SUCCESS=1
    at file:///C:/temp/autosu-studio/scripts/run-paired-evidence.mjs:1228:11
    at ModuleJob.run (node:internal/modules/esm/module_job:430:25)
    at async onImport.tracePromise.__proto__ (node:internal/modules/esm/loader:661:26)
    at async asyncRunEntryPointWithESMLoader (node:internal/modules/run_main:101:5)
  - Corrective plan: Restore the prerequisite and rerun the complete evidence suite.
- **tc02_subtitle / runtime**: screenshot 01_open_page failed: page_unavailable
  - Corrective plan: Restore browser runtime and rerun the testcase.
- **tc02_subtitle / runtime**: screenshot 02_input_ready failed: page_unavailable
  - Corrective plan: Restore browser runtime and rerun the testcase.
- **tc02_subtitle / runtime**: screenshot 03_click_generate failed: page_unavailable
  - Corrective plan: Restore browser runtime and rerun the testcase.
- **tc02_subtitle / runtime**: screenshot 04_result_state failed: page_unavailable
  - Corrective plan: Restore browser runtime and rerun the testcase.
- **tc02_subtitle / runtime**: screenshot 05_audio_ready_or_error failed: page_unavailable
  - Corrective plan: Restore browser runtime and rerun the testcase.
- **tc03_normalize / runtime**: Error: Non-local evidence requires EXPECT_MEDIA_SUCCESS=1
    at file:///C:/temp/autosu-studio/scripts/run-paired-evidence.mjs:1228:11
    at ModuleJob.run (node:internal/modules/esm/module_job:430:25)
    at async onImport.tracePromise.__proto__ (node:internal/modules/esm/loader:661:26)
    at async asyncRunEntryPointWithESMLoader (node:internal/modules/run_main:101:5)
  - Corrective plan: Restore the prerequisite and rerun the complete evidence suite.
- **tc03_normalize / runtime**: screenshot 01_open_page failed: page_unavailable
  - Corrective plan: Restore browser runtime and rerun the testcase.
- **tc03_normalize / runtime**: screenshot 02_input_ready failed: page_unavailable
  - Corrective plan: Restore browser runtime and rerun the testcase.
- **tc03_normalize / runtime**: screenshot 03_click_generate failed: page_unavailable
  - Corrective plan: Restore browser runtime and rerun the testcase.
- **tc03_normalize / runtime**: screenshot 04_result_state failed: page_unavailable
  - Corrective plan: Restore browser runtime and rerun the testcase.
- **tc03_normalize / runtime**: screenshot 05_audio_ready_or_error failed: page_unavailable
  - Corrective plan: Restore browser runtime and rerun the testcase.
- **tc04_mobile_security / runtime**: Error: Non-local evidence requires EXPECT_MEDIA_SUCCESS=1
    at file:///C:/temp/autosu-studio/scripts/run-paired-evidence.mjs:1228:11
    at ModuleJob.run (node:internal/modules/esm/module_job:430:25)
    at async onImport.tracePromise.__proto__ (node:internal/modules/esm/loader:661:26)
    at async asyncRunEntryPointWithESMLoader (node:internal/modules/run_main:101:5)
  - Corrective plan: Restore the prerequisite and rerun the complete evidence suite.
- **tc04_mobile_security / runtime**: screenshot 01_open_page failed: page_unavailable
  - Corrective plan: Restore browser runtime and rerun the testcase.
- **tc04_mobile_security / runtime**: screenshot 02_input_ready failed: page_unavailable
  - Corrective plan: Restore browser runtime and rerun the testcase.
- **tc04_mobile_security / runtime**: screenshot 03_click_generate failed: page_unavailable
  - Corrective plan: Restore browser runtime and rerun the testcase.
- **tc04_mobile_security / runtime**: screenshot 04_result_state failed: page_unavailable
  - Corrective plan: Restore browser runtime and rerun the testcase.
- **tc04_mobile_security / runtime**: screenshot 05_audio_ready_or_error failed: page_unavailable
  - Corrective plan: Restore browser runtime and rerun the testcase.

## Artifact gate

- Gate passed: **true**
- Missing: none
- Empty: none
- Invalid JSON: none
- Binding hash mismatches: 0

Tokens, passwords, cookies, and Authorization headers are redacted and are never written to this report bundle.
