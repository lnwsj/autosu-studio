$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Accept" = "application/json"
}
try {
  $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th/api/activities/9882" -Method GET -Headers $headers
  Write-Host "HTTP_STATUS:$($resp.StatusCode)"
  Write-Host $resp.Content
} catch {
  Write-Host "ERROR:$($_.Exception.Message)"
}
