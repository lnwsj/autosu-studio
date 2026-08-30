$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Content-Type" = "application/json"
  "Accept" = "application/json"
}
$lines = Get-Content -Raw -Path "C:\Users\admin\Documents\codex\autosu-studio\.playwright-cli\min_payloads.json"
$bodies = $lines -split "`n" | Where-Object { $_.Trim().Length -gt 0 }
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
