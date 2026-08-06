# AiSub Studio Paired UI + API Evidence

- Run: `20260805T181531120Z_6cd2bc`
- Base URL: `http://127.0.0.1:55511`
- Verdict: **FAIL**
- Pair completeness: **100%**
- Pair consistency: **100%**
- Checks: **78/80**
- Critical errors: **2**
- Media: `aisub-e2e-en.mp4` (119520 bytes, SHA256 `895f049db777a6557183b19e20e772b78f8039ea578a04825bf0436a0d421156`)

## Test matrix

| Testcase | pair_id | Verdict | Checks | RCA |
|---|---|---:|---:|---|
| tc01_auth_register | 20260805T181531120Z_6cd2bc__tc01_auth_register | PASS | 14/14 | - |
| tc02_subtitle | 20260805T181531120Z_6cd2bc__tc02_subtitle | FAIL | 18/19 | code |
| tc03_normalize | 20260805T181531120Z_6cd2bc__tc03_normalize | PASS | 23/23 | - |
| tc04_mobile_security | 20260805T181531120Z_6cd2bc__tc04_mobile_security | PASS | 21/21 | - |

## Global gates

| Gate | Verdict |
|---|---:|
| no_unexpected_browser_errors_after_close | PASS |
| bundle_wide_secret_and_internal_path_scan | FAIL |
| artifact_manifest_exact_hash_coverage | PASS |

## RCA and corrective plan

- **tc02_subtitle / code**: Acceptance check failed: result_and_final_screens_differ
  - Corrective plan: Correct result_and_final_screens_differ and rerun this paired testcase.

## Artifact gate

- Gate passed: **true**
- Missing: none
- Empty: none
- Invalid JSON: none
- Binding hash mismatches: 0

Tokens, passwords, cookies, and Authorization headers are redacted and are never written to this report bundle.
