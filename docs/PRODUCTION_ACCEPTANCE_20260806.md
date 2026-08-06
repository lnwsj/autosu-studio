# Production acceptance — aisub.cutdee.com — 2026-08-06

## Verdict

**PASS สำหรับขอบเขต Production ที่ทดสอบ**

- Site: `https://aisub.cutdee.com`
- Release: `aisub_20260806_010302`
- Model/language ที่ยืนยัน: `small` / `en`
- Final paired run: `20260805T181945570Z_ffafe1`
- Pair completeness: `100%`
- Pair consistency: `100%`
- Checks: `85/85`
- Critical errors: `0`
- Independent remote-media checks: `40/40`, critical errors `0`

ผลนี้รับรอง workflow ที่ทดสอบ ได้แก่ สมัคร/ยืนยัน session, subtitle real-media,
normalize real-media และ mobile/fail-closed security surfaces ไม่ได้ขยายผลไปรับรอง
model, language, provider หรือ optional feature ที่ไม่ได้เปิดในรอบนี้

## Deployment evidence

| Check | Result |
|---|---|
| DNS | `aisub.cutdee.com` resolved to `157.85.107.40` |
| HTTP | `301` to `https://aisub.cutdee.com/` |
| HTTPS | `200`; TLS verification result `0` |
| Certificate | CN/SAN `aisub.cutdee.com`, issuer Let's Encrypt YE2 |
| Certificate validity | `2026-08-05 16:04:19 UTC` to `2026-11-03 16:04:18 UTC` |
| Certificate SHA-256 fingerprint | `EE:C0:F9:E2:8A:32:DD:F7:15:0F:9E:75:7A:5B:4C:07:13:3E:A0:0F:FA:B2:14:14:18:3F:46:DD:2C:97:4D:CF` |
| Current symlink | `/opt/aisub-studio/releases/aisub_20260806_010302` |
| Service | `active/running`, PID `1674733`, `NRestarts=0` at final verification |
| Backend exposure | listener only on `127.0.0.1:55502` |
| Readiness | database, FFmpeg, worker, model all true |
| Renewal | `certbot.timer` active |
| Legacy regression | `https://freesub.cutdee.com/` returned `200` |

Release archive:

- Path: `C:\temp\autosu-studio-deploy\aisub_20260806_010302\aisub_20260806_010302.tar.gz`
- Size: `2,573,138` bytes
- SHA-256: `38b9b54dcfd827bbe471e342834ae6a0e57870526ca83c307a41a019d99d9b74`
- Package audit: source parity `65/65`, Python syntax `46/46`, no secret/prohibited-file hit
- Rollback backup: `/var/backups/aisub-studio/20260805T181759Z_aisub_20260806_010302`

## Test evidence

### Source contract

- `pytest`: `44 passed`, 1 non-critical Starlette TestClient deprecation warning
- `node --check static/app.js`: passed
- `git diff --check`: passed; only line-ending conversion warnings were reported
- Local sealed contract evidence: [`aisub_local_harness_sealed_rerun_20260806_011636`](reports/aisub_local_harness_sealed_rerun_20260806_011636/report.md), `80/80`
- Local verdict is `PASS_LOCAL_CONTRACT`; it is deliberately not a Production media claim

### Paired Browser UI + API

Final evidence bundle: [`aisub_production_final_20260806_011945`](reports/aisub_production_final_20260806_011945/report.md)

- 4 testcases; each has exactly 5 browser screenshots (`20/20` total)
- API request/response/timing records match `47/47/47`
- Every pair has `pair_id`, screenshot hashes, request ID echo and mode/text hash checks
- Artifact manifest hashes all required files `42/42`; JSON parses `19/19`
- No unexpected browser error, credential leak or internal runtime path in the sealed bundle
- Subtitle job `ca2aa828-a1d2-4c86-a1ff-45f9c80e9c81`: `done`, 8 non-overlapping English cues
- Before/after videos decoded at 720x1280, duration 12.5 seconds and both playback clocks advanced
- Normalize job `1793da29-2146-4642-9124-da9d93ed1f0a`: `done`; authenticated output fetch `200`
- Normalize video decoded at 720x1280, duration 12.5 seconds and playback clock advanced

Primary sealed hashes:

| Artifact | SHA-256 |
|---|---|
| `report.md` | `10dd2de8f1350bd43fb8b7743ad807f6c882c12ee32899119e24080463e86537` |
| `report.html` | `1d9599d33657e85cbb77409a009f6cc6e8886e3332032b4ae734abd0050d506a` |
| `summary.json` | `42f4f6d23d2f3eac92534c7a0782b3dc0b661f498c8304fbf66ff1b4a5437001` |
| `test_matrix.json` | `917ee429aa36140156a363d9c74bfa559ad84f33d451ee0c9f62bc8fbc6c1737` |
| `artifact_manifest.json` | `72291169bf2cc917493ea3c6b2efcd36bb918e41ffab25383a63b5cb2a1934a9` |
| sealed harness | `c73912c2d94ce72090b3596c9df65ef84134049414dcdb6f1f6e64a352e16621` |

### Independent remote-media verification

Evidence root:
`C:\temp\autosu-studio-deploy\aisub_20260806_010302\production_media_final\`

- `media_validation.json`: PASS `40/40`
- Remote/local file size and SHA-256 matched `6/6`
- Subtitle MP4: H.264/AAC, 720x1280, 12.5 seconds, non-silent audio
- Subtitle frames at 1 and 6 seconds visibly contain burned English captions
- Normalize MP4: H.264/AAC, 720x1280, 12.5 seconds, 48 kHz stereo
- Normalize loudness target `-16.0 LUFS`; measured output `-16.02 LUFS`
- Events and journal contain no error-level event, permission denial, PyThaiNLP fallback,
  traceback or engine failure for the two final jobs
- Remote verification staging is owner-only: directory `0700`, files `0600`

## Attempt history and RCA

| Attempt | Verdict | Root cause / action |
|---|---|---|
| `aisub_production_20260806_002504` | FAIL | Hidden model selector caused the first Browser run to stop; harness corrected and rerun |
| `aisub_production_rerun_20260806_002647` | INVALIDATED | Structural checks said PASS, but semantic review found transient/incomplete media state, wrong fixture language, path exposure and PyThaiNLP fallback; result is preserved but must not be cited as acceptance |
| v4 deploy attempt 1 | FAIL before switch | Backup command assumed nginx filename ending `.conf`; corrected to the verified live filename and reran without switching/downtime |
| final v4 deploy + paired run | PASS | Corrected release deployed, media-success run completed, bundle and downloaded VPS media independently audited |

## Known non-blocking observations

- The English cue splitter renders `end-to-end` across two cues as `end -to` / `-end`.
  Timing, readability and language gates pass, but typography can be improved later.
- Stage 04 screenshots for subtitle/normalize captured a transient native-video spinner.
  Stage 05 has no spinner; readyState, dimensions, duration and advancing playback were checked independently.
- The normalize fixture is deliberately a dark portrait frame, so its input/output representative
  frames look identical. Normalize acceptance therefore binds the frame decode to different output
  hash/size, ffprobe, playback and measured loudness rather than treating visual difference alone as proof.
- `sudo nginx -t` passes but reports warnings owned by other VPS vhosts. AiSub and legacy checks pass;
  unrelated vhosts were not modified.
- The Certbot account has no contact email, an operations risk for expiry notifications.
- The deployed archive has a sealed SHA-256/manifests, but the workspace changes are not committed;
  Git base SHA alone is not the full deployed-source provenance.

## Acceptance decision

All required paired artifacts exist, all pair/global gates pass, the final Production jobs completed,
the downloaded files match VPS hashes, representative frames were inspected and live runtime/TLS
checks pass. Release `aisub_20260806_010302` is therefore accepted for the stated tested scope.
