$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Content-Type" = "application/json"
  "Accept" = "application/json"
}

# Cancel all phase todos (1065, 1066, 1067, 1067 already cancelled, 1068, 1069, 1070, 1071)
$oldIds = @(1065, 1066, 1067, 1068, 1069, 1070, 1071)
foreach ($id in $oldIds) {
  $body = '{"status":"cancelled","actor":"ai-full-dev-bot"}'
  try {
    $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th/api/todos/$id/status" -Method PATCH -Headers $headers -Body $body
    Write-Host "CANCEL todo $id HTTP_STATUS:$($resp.StatusCode)"
  } catch {
    Write-Host "CANCEL todo $id ERROR:$($_.Exception.Message)"
  }
}
Write-Host ""

# Create 5 clean ASCII todos
$todos = @(
  @{
    title = "Phase 1: Analyze - read all autosu-studio source files"
    status = "in_progress"
    priority = "high"
    actor = "ai-full-dev-bot"
    assignee = "ai-full-dev-bot"
    project = "autosu-studio"
    site = "https://todo.namnan.co.th"
    due_date = "2026-08-11"
    evidence = "Read MODES.md, .env.example, app/main.py, app/config.py, app/core/autosu_engine.py, app/core/autosu_settings.py, app/core/ffmpeg.py, app/db.py, app/deps.py, app/security.py, app/services/auth_service.py, app/routers/{admin,jobs,uploads,ws}.py, app/workers/{job_worker,retention}.py, static/{app.css,app.js,i18n.js}, tests/*.py"
  }
  @{
    title = "Phase 2: Plan - architecture map, data flow, security, deployment"
    status = "pending"
    priority = "high"
    actor = "ai-full-dev-bot"
    assignee = "ai-full-dev-bot"
    project = "autosu-studio"
    site = "https://todo.namnan.co.th"
    due_date = "2026-08-11"
    evidence = "Generate docs/reports/autosu_program_study_<ts>/architecture.md, data_flow.md, security.md, deployment.md with mermaid diagrams"
  }
  @{
    title = "Phase 3: Execute - implement fixes from Analyze"
    status = "pending"
    priority = "high"
    actor = "ai-full-dev-bot"
    assignee = "ai-full-dev-bot"
    project = "autosu-studio"
    site = "https://todo.namnan.co.th"
    due_date = "2026-08-11"
    evidence = "Make small changes from Analyze: fix imports, fix types, fix config, fix test failures, add documentation"
  }
  @{
    title = "Phase 4: Test - pytest + manual UI/API pair tests with screenshots"
    status = "pending"
    priority = "high"
    actor = "ai-full-dev-bot"
    assignee = "ai-full-dev-bot"
    project = "autosu-studio"
    site = "https://todo.namnan.co.th"
    due_date = "2026-08-11"
    evidence = "pytest tests/, capture screenshots TC01-TC05, save docs/reports/<slug>_<ts>/screenshots/*.png api/*.json pairs/*.json"
  }
  @{
    title = "Phase 5: Evaluate - gate against pair completeness 100% consistency 100% critical_errors == 0"
    status = "pending"
    priority = "high"
    actor = "ai-full-dev-bot"
    assignee = "ai-full-dev-bot"
    project = "autosu-studio"
    site = "https://todo.namnan.co.th"
    due_date = "2026-08-11"
    evidence = "Check acceptance gates: pair_completeness=100, pair_consistency=100, checks_passed==checks_total, critical_errors=0, all required artifacts exist"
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
Write-Host "===== NEW TODO IDS ====="
foreach ($i in $ids) { Write-Host $i }
