# AiSub Studio Paired UI + API Evidence

- Run: `20260807T131144569Z_021741`
- Base URL: `https://aisub.cutdee.com`
- Verdict: **PASS**
- Pair completeness: **100%**
- Pair consistency: **100%**
- Checks: **85/85**
- Critical errors: **0**
- Media: `aisub-e2e-en.mp4` (119520 bytes, SHA256 `895f049db777a6557183b19e20e772b78f8039ea578a04825bf0436a0d421156`)

## Test matrix

| Testcase | pair_id | Verdict | Checks | RCA |
|---|---|---:|---:|---|
| tc01_auth_register | 20260807T131144569Z_021741__tc01_auth_register | PASS | 14/14 | - |
| tc02_subtitle | 20260807T131144569Z_021741__tc02_subtitle | PASS | 24/24 | - |
| tc03_normalize | 20260807T131144569Z_021741__tc03_normalize | PASS | 23/23 | - |
| tc04_mobile_security | 20260807T131144569Z_021741__tc04_mobile_security | PASS | 21/21 | - |

## Global gates

| Gate | Verdict |
|---|---:|
| no_unexpected_browser_errors_after_close | PASS |
| bundle_wide_secret_and_internal_path_scan | PASS |
| artifact_manifest_exact_hash_coverage | PASS |

## RCA and corrective plan

- None

## Artifact gate

- Gate passed: **true**
- Missing: none
- Empty: none
- Invalid JSON: none
- Binding hash mismatches: 0

Tokens, passwords, cookies, and Authorization headers are redacted and are never written to this report bundle.
