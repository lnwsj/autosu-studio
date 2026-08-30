$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Content-Type" = "application/json"
  "Accept" = "application/json"
}

# Update remaining todos to "todo" status (kanban "to do")
$todoIds = @(1073, 1074, 1075, 1076)
foreach ($id in $todoIds) {
  $body = '{"status":"todo","actor":"ai-full-dev-bot"}'
  Write-Host "===== PATCH todos/$id/status -> todo ====="
  try {
    $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th/api/todos/$id/status" -Method PATCH -Headers $headers -Body $body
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
  Write-Host ""
}
