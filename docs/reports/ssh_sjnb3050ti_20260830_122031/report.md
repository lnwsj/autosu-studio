# SSH connectivity report — sjnb3050ti

Project ID: `autosu-studio`  
Project Name: `AutoSu Studio`  
Repo Root: `C:\Users\admin\Documents\codex\autosu-studio`  
Environment: remote SSH session over Tailscale  
Source of Truth: terminal evidence + AI Full Dev API + Notion operating rules  
Notion Hub: `https://www.notion.so/3435a17a475f818bae05c4dca1bb6aba`  
Project Rules: `https://app.notion.com/p/3b15a17a475f81379423fa1abf138d5d`  
AI Full Dev: `https://todo.namnan.co.th`  
Last Updated: `2026-08-30`

## Result

**PASS for the requested SSH connectivity scope.** The supplied `sj55` credential authenticated to `sjnb3050ti`. A read-only identity probe returned `WHOAMI=sj55`, `HOSTNAME=sjnb3050ti`, `PWD=/home/sj55`, and `UID=1000`; the session closed cleanly with exit code `0`.

This is not a web-app testcase. The global Browser UI + HTTP API pairing gate was therefore **not applicable** and is not claimed as passed. The protocol-specific request/response pair is complete and consistent in `api/`, `pairs/`, and `logs/`.

## Evidence

- DNS resolved `sjnb3050ti` to `sjnb3050ti.tail8cb118.ts.net` / `100.120.135.44`.
- TCP port `22` succeeded through the `Tailscale` interface.
- OpenSSH client: `C:\Windows\System32\OpenSSH\ssh.exe`, version `9.5.0.4`.
- SSH host key was accepted and recorded by the local OpenSSH client as `ssh-ed25519`; the key material is not needed for the result and is omitted here.
- Interactive login reached the remote shell prompt.
- Read-only remote command output is preserved in `logs/ssh_session.log` and normalized in `api/response.json`.
- Desktop capture is retained at `screenshots/01_terminal_current.png`. It is a context screenshot, not a claim that the PNG itself contains the terminal transcript.

## AI Full Dev tracking

- Plan created before the probe: `2594`; closeout PATCH returned `HTTP 200 {"ok":true}` and final status is `done`.
- Activity created before the probe: `13344`; closeout PATCH returned `HTTP 200 {"ok":true}` and final status is `done`.
- Project used: `autosu-studio` (confirmed from Notion and existing AI Full Dev records; not inferred from a fixed project default).
- Raw SSH password and AI Full Dev token were not written to this report, JSON evidence, screenshot, or logs.

## Checks

| Check | Result |
|---|---|
| Project scope resolved | PASS |
| AI Full Dev pre-log | PASS |
| DNS resolution | PASS |
| TCP `sjnb3050ti:22` | PASS |
| SSH password authentication | PASS |
| Remote identity matches requested account/host | PASS |
| Read-only probe and clean close | PASS |
| Secret persistence scan | PASS |
| Browser UI screenshot gate | NOT_APPLICABLE_SSH |
| HTTP API pair gate | NOT_APPLICABLE_SSH |

## Files

- `summary.json`
- `test_matrix.json`
- `api/request.json`
- `api/response.json`
- `api/timing.json`
- `api/ai_full_dev_status_request.json`
- `api/ai_full_dev_status_response.json`
- `pairs/SSH_sjnb3050ti_20260830_122031__binding.json`
- `logs/preflight.log`
- `logs/ssh_session.log`
- `logs/ai_full_dev_pre.log`
- `logs/ai_full_dev_post.log`
- `screenshots/01_terminal_current.png`

## Boundary

This proves SSH authentication and a minimal read-only shell probe only. It does not prove application health, GPU availability, deployment state, repository state, or permission to perform changes on the remote host.
