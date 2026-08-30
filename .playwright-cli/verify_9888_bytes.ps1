$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Accept" = "application/json"
}
try {
  $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th/api/activities/9888" -Method GET -Headers $headers
  $bytes = $resp.RawContentStream.ToArray()
  # Find "title":
  $utf8 = [System.Text.Encoding]::UTF8
  $content = $utf8.GetString($bytes)
  $idx = $content.IndexOf('"title":"')
  if ($idx -ge 0) {
    $start = $idx + 9
    $end = $content.IndexOf('"', $start)
    $titleBytes = $bytes[$idx..($idx + 200)]
    Write-Host "Bytes around title (hex):"
    foreach ($b in $titleBytes[0..([Math]::Min(80, $titleBytes.Length - 1))]) {
      Write-Host -NoNewline ("{0:X2} " -f $b)
    }
    Write-Host ""
    Write-Host "Decoded (UTF-8):"
    $titleStr = $utf8.GetString($bytes, $start, $end - $start)
    Write-Host $titleStr
    Write-Host "Bytes count: $($end - $start)"
  }
} catch {
  Write-Host "ERROR:$($_.Exception.Message)"
}
