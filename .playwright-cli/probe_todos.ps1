$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Accept" = "application/json"
}
try {
  $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th/api/todos?limit=1" -Method GET -Headers $headers
  Write-Host "HTTP_STATUS:$($resp.StatusCode)"
  $c = $resp.Content
  if ($c.Length -gt 2000) { $c = $c.Substring(0, 2000) }
  Write-Host $c
} catch {
  Write-Host "ERROR:$($_.Exception.Message)"
}
