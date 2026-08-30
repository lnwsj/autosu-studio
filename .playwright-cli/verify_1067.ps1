$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Accept" = "application/json"
}

try {
  $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th/api/todos/1067" -Method GET -Headers $headers
  $bytes = $resp.RawContentStream.ToArray()
  $content = [System.Text.Encoding]::UTF8.GetString($bytes)
  Write-Host "Bytes: $($bytes.Length)"
  Write-Host "Content: $content"
} catch {
  Write-Host "ERROR:$($_.Exception.Message)"
}
