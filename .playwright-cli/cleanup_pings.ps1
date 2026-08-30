$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Content-Type" = "application/json"
  "Accept" = "application/json"
}

# Bulk-update pings (9882, 9883, 9884, 9885) to cancelled
$body = '{"ids":[9882,9883,9884,9885],"status":"cancelled","actor":"ai-full-dev-bot"}'
try {
  $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th/api/activities/bulk-status" -Method POST -Headers $headers -Body $body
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
