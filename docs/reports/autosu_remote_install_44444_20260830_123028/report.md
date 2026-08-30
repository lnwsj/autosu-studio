# BLOCKED report — AutoSu Studio remote install on port 44444

Project ID: `autosu-studio`  
Project Name: `AutoSu Studio`  
Repo Root: `C:\Users\admin\Documents\codex\autosu-studio`  
Environment: remote target `sjnb3050ti` / local preflight  
Source of Truth: repository inspection + SSH/network evidence + AI Full Dev API + Notion operating rules  
Notion Hub: `https://www.notion.so/3435a17a475f818bae05c4dca1bb6aba`  
Project Rules: `https://app.notion.com/p/3b15a17a475f81379423fa1abf138d5d`  
AI Full Dev: `https://todo.namnan.co.th`  
Last Updated: `2026-08-30`

## Verdict

**BLOCKED — installation and port 44444 startup were not performed.**

The network path to `sjnb3050ti:22` is healthy, but the current interactive SSH login was denied twice with the supplied credential. A non-interactive public-key probe also failed with exit code `255`. The remote repo path and remote port `44444` could not be inspected safely.

There is a second independent local finding: local port `44444` is already bound on `0.0.0.0` and `::` by Windows `Remote Desktop Services` (`TermService`, PID `2004`). It was not stopped or changed.

## RCA

- Classification: `external/authentication` for the remote blocker; `runtime/resource-conflict` for the local port finding.
- Remote TCP connectivity: PASS (`100.120.135.44:22`, Tailscale).
- Password authentication: FAIL — two prompts returned `Permission denied, please try again`.
- Public-key authentication: FAIL — `Permission denied (publickey,password)`; exit `255`.
- Local port availability: FAIL — port `44444` belongs to `Remote Desktop Services`.
- No source files, `.env`, remote files, services, or firewall rules were changed.

## Required access / decision

1. Confirm or restore an authentication method for `sj55@sjnb3050ti` on `sjnb3050ti` (prefer an SSH public key or a verified current password; do not place the secret in repo evidence).
2. Confirm that the intended target is the remote host `sjnb3050ti`, not this local checkout.
3. If the intended target is local, port `44444` must be freed or another port must be authorized; `Remote Desktop Services` must not be stopped implicitly.

## Next corrective run

After access is restored, rerun the same preflight, locate the actual `autosu-studio` repo on the remote host, preserve existing data/runtime, create an isolated environment if needed, install `requirements.txt`, start a new instance with `APP_PORT=44444`, then run paired Browser UI + HTTP API health checks and finalize the report.

## Evidence gates

| Gate | Result | Evidence |
|---|---|---|
| Project resolution | PASS | Notion project page + AI Full Dev records |
| AI Full Dev pre-log | PASS | `logs/ai_full_dev_pre.log` |
| Network/DNS/TCP 22 | PASS | `logs/preflight.log` |
| SSH password authentication | FAIL | `logs/ssh_auth.log`, `api/response.json` |
| SSH key authentication | FAIL | `api/response.json`, `api/timing.json` |
| Remote repo/port inspection | BLOCKED | Authentication blocker |
| Install/start on 44444 | BLOCKED | Not executed |
| Browser UI + HTTP API pair | FAIL_INCOMPLETE / NOT_RUN | No app instance was safely started |
| Secret scan | PASS | report pack scan; raw secret omitted |

## AI Full Dev tracking

- Plan `2595`: created before remote work; final status `blocked`.
- Activity `13347`: created before remote work; final status `blocked`.
- Debug item: created for the authentication/port blocker; see closeout API evidence.
- Raw SSH password and AI Full Dev token are not present in this report pack.

## Artifact list

- `report.md`
- `report.html`
- `summary.json`
- `test_matrix.json`
- `api/request.json`
- `api/response.json`
- `api/timing.json`
- `api/ai_full_dev_status_request.json`
- `api/ai_full_dev_status_response.json`
- `pairs/AUTOSU_REMOTE_INSTALL_44444_20260830_123028__binding.json`
- `logs/preflight.log`
- `logs/ssh_auth.log`
- `logs/rca.log`
- `logs/ai_full_dev_pre.log`
- `logs/ai_full_dev_post.log`
- `screenshots/00_previous_ssh_context.png` (historical context only; current capture failed because the OS returned an invalid display handle)
