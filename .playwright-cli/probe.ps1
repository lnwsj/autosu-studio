$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
}
foreach ($path in @("/api/activities", "/api/plans", "/api/todos", "/api/debug_items")) {
  Write-Host "===== GET $path ====="
  try {
    $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th$path" -Method GET -Headers $headers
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
