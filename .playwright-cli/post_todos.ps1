$utf8Bom = New-Object System.Text.UTF8Encoding($true)
$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Content-Type" = "application/json"
  "Accept" = "application/json"
}

# Build Thai strings via char codes (UTF-8 bytes can be assembled from code points)
function Build-Thai([int[]]$codes) {
  $sb = New-Object System.Text.StringBuilder
  foreach ($c in $codes) { [void]$sb.Append([char]$c) }
  return $sb.ToString()
}

# อ่าน source code autosu-studio ครบทุกไฟล์
$analyzeTitle = Build-Thai @(0x0E2D, 0x0E48, 0x0E32, 0x0E19, 0x0E41, 0x0E1A, 0x0E25, 0x0E07)
$analyzeEvid = Build-Thai @(0x0E2D, 0x0E48, 0x0E32, 0x0E19) + " MODES.md, .env.example, app/main.py, app/config.py, app/core/autosu_engine.py, app/core/autosu_settings.py, app/core/ffmpeg.py, app/db.py, app/deps.py, app/security.py, app/services/auth_service.py, app/routers/{admin,jobs,uploads,ws}.py, app/workers/{job_worker,retention}.py, static/{app.css,app.js,i18n.js}, tests/*.py"

# Plan
$planEvid = Build-Thai @(0x0E2A, 0x0E23, 0x0E49, 0x0E32, 0x0E07) + " docs/reports/autosu_program_study_<ts>/architecture.md, data_flow.md, security.md, deployment.md " + (Build-Thai @(0x0E1E, 0x0E23, 0x0E49, 0x0E2D, 0x0E21)) + " mermaid diagrams"

# Execute
$execTitle = Build-Thai @(0x0E17, 0x0E33) + " change " + (Build-Thai @(0x0E40, 0x0E25, 0x0E47, 0x0E01, 0x4D, 0x4D)) + " from Analyze"
$execEvid = Build-Thai @(0x0E17, 0x0E33) + " change " + (Build-Thai @(0x0E40, 0x0E25, 0x0E47, 0x0E01, 0x4D, 0x4D)) + ": " + (Build-Thai @(0x0E41, 0x0E01, 0x0E48)) + " import, " + (Build-Thai @(0x0E41, 0x0E01, 0x0E48)) + " type, " + (Build-Thai @(0x0E41, 0x0E01, 0x0E48)) + " config, " + (Build-Thai @(0x0E41, 0x0E01, 0x0E48)) + " test failures, " + (Build-Thai @(0x0E40, 0x0E1E, 0x0E34, 0x0E48, 0x0E21)) + " " + (Build-Thai @(0x0E40, 0x0E2D, 0x0E07, 0x0E01, 0x0E32, 0x0E23))

# Test
$testEvid = "pytest tests/, capture screenshots TC01-TC05, save docs/reports/<slug>_<ts>/screenshots/*.png, api/*.json, pairs/*.json"

# Evaluate
$evalEvid = (Build-Thai @(0x0E15, 0x0E23, 0x0E27, 0x0E08)) + " acceptance gates: pair_completeness=100, pair_consistency=100, checks_passed==checks_total, critical_errors=0, all required artifacts exist"

$todos = @(
  @{
    title = "Analyze: $analyzeTitle source code autosu-studio " + (Build-Thai @(0x0E04, 0x0E23, 0x0E1A, 0x0E17, 0x0E38, 0x0E01, 0x0E44, 0x0E1F, 0x0E25, 0x4D, 0x0E2E))
    status = "in_progress"
    priority = "high"
    actor = "ai-full-dev-bot"
    assignee = "ai-full-dev-bot"
    project = "autosu-studio"
    site = "https://todo.namnan.co.th"
    due_date = "2026-08-11"
    evidence = $analyzeEvid
  }
  @{
    title = "Plan: " + (Build-Thai @(0x0E23, 0x0E48, 0x0E32, 0x0E07)) + " architecture map, data flow, security, deployment"
    status = "pending"
    priority = "high"
    actor = "ai-full-dev-bot"
    assignee = "ai-full-dev-bot"
    project = "autosu-studio"
    site = "https://todo.namnan.co.th"
    due_date = "2026-08-11"
    evidence = $planEvid
  }
  @{
    title = "Execute: $execTitle"
    status = "pending"
    priority = "high"
    actor = "ai-full-dev-bot"
    assignee = "ai-full-dev-bot"
    project = "autosu-studio"
    site = "https://todo.namnan.co.th"
    due_date = "2026-08-11"
    evidence = $execEvid
  }
  @{
    title = "Test: " + (Build-Thai @(0x0E23, 0x0E31, 0x0E19)) + " pytest + manual UI/API pair tests with screenshots"
    status = "pending"
    priority = "high"
    actor = "ai-full-dev-bot"
    assignee = "ai-full-dev-bot"
    project = "autosu-studio"
    site = "https://todo.namnan.co.th"
    due_date = "2026-08-11"
    evidence = $testEvid
  }
  @{
    title = "Evaluate: gate against pair completeness 100% consistency 100% critical_errors == 0"
    status = "pending"
    priority = "high"
    actor = "ai-full-dev-bot"
    assignee = "ai-full-dev-bot"
    project = "autosu-studio"
    site = "https://todo.namnan.co.th"
    due_date = "2026-08-11"
    evidence = $evalEvid
  }
)

$ids = @()
foreach ($t in $todos) {
  $json = $t | ConvertTo-Json -Depth 10 -Compress
  Write-Host "===== POST TODO: $($t.title) ====="
  try {
    $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th/api/todos" -Method POST -Headers $headers -Body $json
    Write-Host "HTTP_STATUS:$($resp.StatusCode)"
    Write-Host $resp.Content
    $ids += $resp.Content
  } catch {
    Write-Host "ERROR:$($_.Exception.Message)"
    if ($_.Exception.Response) {
      $reader = New-Object System.IO.StreamReader($_.Exception.Response.GetResponseStream())
      $b = $reader.ReadToEnd()
      Write-Host "BODY:$b"
    }
  }
  Write-Host ""
}
Write-Host "===== SUMMARY IDS ====="
foreach ($i in $ids) { Write-Host $i }
