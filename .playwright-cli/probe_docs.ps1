$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Accept" = "application/json"
}
try {
  $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th/docs" -Method GET -Headers $headers
  Write-Host "HTTP_STATUS:$($resp.StatusCode)"
  $c = $resp.Content
  if ($c.Length -gt 50000) { $c = $c.Substring(0, 50000) }
  Add-Content -Path "C:\Users\admin\Documents\codex\autosu-studio\.playwright-cli\docs.html" -Value $c
  Write-Host "Saved to docs.html"
} catch {
  Write-Host "ERROR:$($_.Exception.Message)"
}
