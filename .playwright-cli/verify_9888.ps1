$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Accept" = "application/json"
}
try {
  $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th/api/activities/9888" -Method GET -Headers $headers
  $bytes = $resp.RawContentStream.ToArray()
  $content = [System.Text.Encoding]::UTF8.GetString($bytes)
  Write-Host $content
} catch {
  Write-Host "ERROR:$($_.Exception.Message)"
}
