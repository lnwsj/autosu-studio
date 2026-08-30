$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Accept" = "application/json"
}

Write-Host "=========================================="
Write-Host "FINAL VERIFICATION"
Write-Host "=========================================="

$checks = @(
  @{ url = "https://todo.namnan.co.th/api/activities/9888"; name = "activity 9888" },
  @{ url = "https://todo.namnan.co.th/api/plans/2015"; name = "plan 2015" },
  @{ url = "https://todo.namnan.co.th/api/todos/1072"; name = "todo 1072 (Analyze)" },
  @{ url = "https://todo.namnan.co.th/api/todos/1073"; name = "todo 1073 (Plan)" },
  @{ url = "https://todo.namnan.co.th/api/todos/1074"; name = "todo 1074 (Execute)" },
  @{ url = "https://todo.namnan.co.th/api/todos/1075"; name = "todo 1075 (Test)" },
  @{ url = "https://todo.namnan.co.th/api/todos/1076"; name = "todo 1076 (Evaluate)" }
)

foreach ($c in $checks) {
  try {
    $resp = Invoke-WebRequest -Uri $c.url -Method GET -Headers $headers
    $bytes = $resp.RawContentStream.ToArray()
    $content = [System.Text.Encoding]::UTF8.GetString($bytes)
    $data = $content | ConvertFrom-Json
    $item = $data.item
    Write-Host "$($c.name): id=$($item.id) status=$($item.status) priority=$($item.priority) project=$($item.project) title=$($item.title)"
  } catch {
    Write-Host "$($c.name): ERROR $($_.Exception.Message)"
  }
}
