$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Content-Type" = "application/json"
  "Accept" = "application/json"
}

# Try other status values for todos
$statuses = @("open", "todo", "in_progress", "in-progress", "doing", "done", "completed", "blocked")
foreach ($s in $statuses) {
  $body = "{`"status`":`"$s`",`"actor`":`"ai-full-dev-bot`"}"
  try {
    $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th/api/todos/1072/status" -Method PATCH -Headers $headers -Body $body
    Write-Host "PATCH status=$s HTTP_STATUS:$($resp.StatusCode) $($resp.Content)"
    break
  } catch {
    Write-Host "PATCH status=$s ERROR"
  }
}
