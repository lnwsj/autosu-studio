$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Accept" = "application/json"
}
$body = '{"actor":"ai-full-dev-bot","status":"in_progress","priority":"high","due_date":"2026-08-11","project":"autosu-studio","site":"https://todo.namnan.co.th","evidence":"git repo: C:/Users/admin/Documents/codex/autosu-studio","owner":"ai-full-dev-bot","machine_name":"CPU=Unknown|CORE=Unknown|RAM=Unknown|GPU=Unknown|SSD=Unknown","title":"ping"}'
try {
  $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th/api/activities" -Method POST -Headers $headers -Body $body
  Write-Host "HTTP_STATUS:$($resp.StatusCode)"
  Write-Host $resp.Content
} catch {
  Write-Host "ERROR:$($_.Exception.Message)"
  if ($_.Exception.Response) {
    $reader = New-Object System.IO.StreamReader($_.Exception.Response.GetResponseStream())
    $b = $reader.ReadToEnd()
    Write-Host "BODY:$b"
  }
}
