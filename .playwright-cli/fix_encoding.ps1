$utf8Bom = New-Object System.Text.UTF8Encoding($true)
# Read the existing file (or build from scratch)
$json = @"
{
  "title": "Plan: Study autosu-studio deeply - Analyze Plan Execute Test Evaluate",
  "status": "in_progress",
  "priority": "high",
  "actor": "ai-full-dev-bot",
  "owner": "ai-full-dev-bot",
  "project": "autosu-studio",
  "site": "https://todo.namnan.co.th",
  "due_date": "2026-08-11",
  "evidence": "Activity 9888 linked. Plan covers Analyze: read MODES.md, app/main.py, app/config.py, app/core/*, app/routers/*, app/workers/*, app/db.py, app/deps.py, app/security.py, app/services/auth_service.py, static/* | Plan: enumerate routes, schemas, settings, jobs, ffmpeg, retention, uploads, ws | Execute: build understanding, run tests/test_*.py, generate docs/reports/<slug>_<ts>/report.md html summary.json test_matrix.json | Test: run pytest + manual UI/API pair tests with screenshots | Evaluate: gate against pair completeness 100 percent, consistency 100 percent, checks_passed == checks_total, critical_errors == 0"
}
"@
[System.IO.File]::WriteAllText("C:\Users\admin\Documents\codex\autosu-studio\.playwright-cli\plan_payload.json", $json, $utf8Bom)
Write-Host "OK"
