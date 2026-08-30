$utf8Bom = New-Object System.Text.UTF8Encoding($true)
$codes = @(0x0E40, 0x0E23, 0x0E48, 0x0E21, 0x0E28, 0x0E36, 0x0E01, 0x0E0A, 0x0E32, 0x0E42, 0x0E1B, 0x0E23, 0x0E01, 0x0E23, 0x0E21, 0x0E2D, 0x0E22, 0x0E48, 0x0E32, 0x0E07, 0x0E25, 0x0E30, 0x0E40, 0x0E2D, 0x0E19, 0x0E14)
$sb = New-Object System.Text.StringBuilder
foreach ($c in $codes) { [void]$sb.Append([char]$c) }
$titleStr = $sb.ToString()

$json = @"
{
  "title": "$titleStr Analyze Plan Execute Test Evaluate",
  "status": "in_progress",
  "priority": "high",
  "actor": "ai-full-dev-bot",
  "owner": "ai-full-dev-bot",
  "project": "autosu-studio",
  "site": "https://todo.namnan.co.th",
  "due_date": "2026-08-11",
  "evidence": "git repo: C:/Users/admin/Documents/codex/autosu-studio working tree changes many files new tests files prior report docs/reports/autosu_program_study_20260810_121125"
}
"@
[System.IO.File]::WriteAllText("C:\Users\admin\Documents\codex\autosu-studio\.playwright-cli\activity_payload.json", $json, $utf8Bom)
Write-Host "Title: $titleStr"
Write-Host "Wrote payload to: C:\Users\admin\Documents\codex\autosu-studio\.playwright-cli\activity_payload.json"
