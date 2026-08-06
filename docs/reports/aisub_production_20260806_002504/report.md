# AiSub Studio Paired UI + API Evidence

- Run: `20260805T172511331Z_48f92e`
- Base URL: `https://aisub.cutdee.com`
- Verdict: **FAIL**
- Pair completeness: **100%**
- Pair consistency: **100%**
- Checks: **57/58**
- Critical errors: **1**
- Media: `aisub-e2e-en.mp4` (119520 bytes, SHA256 `895f049db777a6557183b19e20e772b78f8039ea578a04825bf0436a0d421156`)

## Test matrix

| Testcase | pair_id | Verdict | Checks | RCA |
|---|---|---:|---:|---|
| tc01_auth_register | 20260805T172511331Z_48f92e__tc01_auth_register | PASS | 12/12 | - |
| tc02_subtitle | 20260805T172511331Z_48f92e__tc02_subtitle | FAIL | 9/10 | runtime |
| tc03_normalize | 20260805T172511331Z_48f92e__tc03_normalize | PASS | 18/18 | - |
| tc04_mobile_security | 20260805T172511331Z_48f92e__tc04_mobile_security | PASS | 18/18 | - |

## RCA and corrective plan

- **tc02_subtitle / runtime**: locator.selectOption: Timeout 30000ms exceeded.
Call log:
[2m  - waiting for locator('#opt-model')[22m
[2m    - locator resolved to <select id="opt-model">…</select>[22m
[2m  - attempting select option action[22m
[2m    2 × waiting for element to be visible and enabled[22m
[2m      - element is not visible[22m
[2m    - retrying select option action[22m
[2m    - waiting 20ms[22m
[2m    2 × waiting for element to be visible and enabled[22m
[2m      - element is not visible[22m
[2m    - retrying select option action[22m
[2m      - waiting 100ms[22m
[2m    59 × waiting for element to be visible and enabled[22m
[2m       - element is not visible[22m
[2m     - retrying select option action[22m
[2m       - waiting 500ms[22m

    at subtitleFlow (C:\temp\autosu-studio\scripts\run-paired-evidence.mjs:492:23)
    at async runPair (C:\temp\autosu-studio\scripts\run-paired-evidence.mjs:430:5)
    at async file:///C:/temp/autosu-studio/scripts/run-paired-evidence.mjs:742:3
  - Corrective plan: Apply the smallest safe correction and rerun this testcase.

## Artifact gate

- Required artifacts present: **true**
- Missing: none

Tokens, passwords, cookies, and Authorization headers are redacted and are never written to this report bundle.
