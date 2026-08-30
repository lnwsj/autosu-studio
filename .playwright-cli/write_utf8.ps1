$utf8Bom = New-Object System.Text.UTF8Encoding($true)
$content = @'
{
  "title": "เริ่มศึกษาโปรแกรมอย่างละเอียด Analyze Plan Execute Test Evaluate",
  "status": "in_progress",
  "priority": "high",
  "actor": "ai-full-dev-bot",
  "owner": "ai-full-dev-bot",
  "project": "autosu-studio",
  "site": "https://todo.namnan.co.th",
  "due_date": "2026-08-11",
  "evidence": "git repo: C:/Users/admin/Documents/codex/autosu-studio working tree changes many files new tests files prior report docs/reports/autosu_program_study_20260810_121125"
}
'@
[System.IO.File]::WriteAllText("C:\Users\admin\Documents\codex\autosu-studio\.playwright-cli\activity_payload.json", $content, $utf8Bom)
Write-Host "Saved with UTF-8 BOM"
