$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Accept" = "application/json"
}
$paths = @("/", "/api", "/api/", "/docs", "/openapi.json", "/api/activities/schema", "/api/schema")
foreach ($p in $paths) {
  Write-Host "===== GET $p ====="
  try {
    $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th$($p)" -Method GET -Headers $headers
    Write-Host "HTTP_STATUS:$($resp.StatusCode)"
    $c = $resp.Content
    if ($c.Length -gt 500) { $c = $c.Substring(0, 500) + "..." }
    Write-Host $c
  } catch {
    Write-Host "ERROR:$($_.Exception.Message)"
  }
  Write-Host ""
}
