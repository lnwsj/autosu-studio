$utf8Bom = New-Object System.Text.UTF8Encoding($true)
$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Content-Type" = "application/json"
  "Accept" = "application/json"
}

# Use Unicode escapes for Thai characters
$execTitle = "Execute: \u0E17\u0E33 change \u0E40\u0E25\u0E47\u0E01\u0E46 from Analyze"
$execEvid = "\u0E17\u0E33 change \u0E40\u0E25\u0E47\u0E01\u0E46: \u0E41\u0E01\u0E49 import, \u0E41\u0E01\u0E49 type, \u0E41\u0E01\u0E49 config, \u0E41\u0E01\u0E49 test failures, \u0E40\u0E1E\u0E34\u0E48\u0E21 \u0E40\u0E2D\u0E07\u0E01\u0E32\u0E23"

$jsonStr = "{`"title`":`"$execTitle`",`"status`":`"pending`",`"priority`":`"high`",`"actor`":`"ai-full-dev-bot`",`"assignee`":`"ai-full-dev-bot`",`"project`":`"autosu-studio`",`"site`":`"https://todo.namnan.co.th`",`"due_date`":`"2026-08-11`",`"evidence`":`"$execEvid`"}"

Write-Host "===== CANCEL todo 1070 ====="
try {
  $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th/api/todos/1070/status" -Method PATCH -Headers $headers -Body '{"status":"cancelled","actor":"ai-full-dev-bot"}'
  Write-Host "HTTP_STATUS:$($resp.StatusCode)"
  Write-Host $resp.Content
} catch {
  Write-Host "ERROR:$($_.Exception.Message)"
}
Write-Host ""

Write-Host "===== POST new todo with Unicode escapes ====="
try {
  $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th/api/todos" -Method POST -Headers $headers -Body $jsonStr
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
