$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Content-Type" = "application/json"
  "Accept" = "application/json"
}
$bodies = @(
  '{"title":"ping","status":"in_progress","priority":"high","actor":"ai-full-dev-bot","owner":"ai-full-dev-bot","project":"autosu-studio","site":"https://todo.namnan.co.th","due_date":"2026-08-11","evidence":"git repo autosu-studio"}',
  '{"title":"ping","status":"in_progress","actor":"ai-full-dev-bot","owner":"ai-full-dev-bot","project":"autosu-studio","site":"https://todo.namnan.co.th"}',
  '{"title":"ping"}',
  '{"status":"in_progress"}',
  '{"title":"ping","status":"in_progress","priority":"high"}'
)
foreach ($b in $bodies) {
  Write-Host "===== TRY: $b ====="
  try {
    $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th/api/activities" -Method POST -Headers $headers -Body $b
    Write-Host "HTTP_STATUS:$($resp.StatusCode)"
    Write-Host $resp.Content
  } catch {
    Write-Host "ERROR:$($_.Exception.Message)"
    if ($_.Exception.Response) {
      $reader = New-Object System.IO.StreamReader($_.Exception.Response.GetResponseStream())
      $body = $reader.ReadToEnd()
      Write-Host "BODY:$body"
    }
  }
  Write-Host ""
}
