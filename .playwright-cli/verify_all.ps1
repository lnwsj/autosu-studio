$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Accept" = "application/json"
}

$ids = @{
  "activity 9888" = "https://todo.namnan.co.th/api/activities/9888"
  "plan 2015"     = "https://todo.namnan.co.th/api/plans/2015"
  "todo 1065"     = "https://todo.namnan.co.th/api/todos/1065"
  "todo 1066"     = "https://todo.namnan.co.th/api/todos/1066"
  "todo 1067"     = "https://todo.namnan.co.th/api/todos/1067"
  "todo 1068"     = "https://todo.namnan.co.th/api/todos/1068"
  "todo 1069"     = "https://todo.namnan.co.th/api/todos/1069"
}

foreach ($kv in $ids.GetEnumerator()) {
  Write-Host "===== $($kv.Key) ====="
  try {
    $resp = Invoke-WebRequest -Uri $kv.Value -Method GET -Headers $headers
    Write-Host "HTTP_STATUS:$($resp.StatusCode)"
    $c = $resp.Content
    if ($c.Length -gt 600) { $c = $c.Substring(0, 600) + "..." }
    Write-Host $c
  } catch {
    Write-Host "ERROR:$($_.Exception.Message)"
  }
  Write-Host ""
}
