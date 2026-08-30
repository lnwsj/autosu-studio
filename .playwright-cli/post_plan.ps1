$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Content-Type" = "application/json"
  "Accept" = "application/json"
}
$body = Get-Content -Raw -Path "C:\Users\admin\Documents\codex\autosu-studio\.playwright-cli\plan_payload.json"
try {
  $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th/api/plans" -Method POST -Headers $headers -Body $body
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
