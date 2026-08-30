$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Accept" = "application/json"
}
try {
  $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th/api/activities?limit=1" -Method GET -Headers $headers
  Write-Host "HTTP_STATUS:$($resp.StatusCode)"
  $content = $resp.Content
  if ($content.Length -gt 2000) {
    Write-Host $content.Substring(0, 2000)
  } else {
    Write-Host $content
  }
} catch {
  Write-Host "ERROR:$($_.Exception.Message)"
  if ($_.Exception.Response) {
    $reader = New-Object System.IO.StreamReader($_.Exception.Response.GetResponseStream())
    $b = $reader.ReadToEnd()
    Write-Host "BODY:$b"
  }
}
