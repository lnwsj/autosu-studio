$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Content-Type" = "application/json"
  "Accept" = "application/json"
}

# Activity 9888 title has Thai replaced with ? by server. PATCH it to ASCII.
$body = '{"title":"Study autosu-studio deeply - Analyze Plan Execute Test Evaluate"}'
Write-Host "===== PATCH activity 9888 title ====="
try {
  $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th/api/activities/9888" -Method PATCH -Headers $headers -Body $body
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
