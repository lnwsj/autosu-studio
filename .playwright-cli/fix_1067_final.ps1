$utf8Bom = New-Object System.Text.UTF8Encoding($true)
$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Content-Type" = "application/json"
  "Accept" = "application/json"
}

# Build Thai strings via char codes
function Build-Thai([int[]]$codes) {
  $sb = New-Object System.Text.StringBuilder
  foreach ($c in $codes) { [void]$sb.Append([char]$c) }
  return $sb.ToString()
}

# Execute title: "ทำ change เล็กๆ from Analyze"
$execTitle = Build-Thai @(0x0E17, 0x0E33) + " change " + (Build-Thai @(0x0E40, 0x0E25, 0x0E47, 0x0E01)) + " from Analyze"

# Evidence: "ทำ change เล็กๆ: แก้ import, แก้ type, แก้ config, แก้ test failures, เพิ่ม เอกสาร"
$execEvid = Build-Thai @(0x0E17, 0x0E33) + " change " + (Build-Thai @(0x0E40, 0x0E25, 0x0E47, 0x0E01)) + ": " + (Build-Thai @(0x0E41, 0x0E01, 0x0E48)) + " import, " + (Build-Thai @(0x0E41, 0x0E01, 0x0E48)) + " type, " + (Build-Thai @(0x0E41, 0x0E01, 0x0E48)) + " config, " + (Build-Thai @(0x0E41, 0x0E01, 0x0E48)) + " test failures, " + (Build-Thai @(0x0E40, 0x0E1E, 0x0E34, 0x0E48, 0x0E21)) + " " + (Build-Thai @(0x0E40, 0x0E2D, 0x0E07, 0x0E01, 0x0E32, 0x0E23))

# Cancel the broken one and create a fresh one
$body1 = '{"status":"cancelled","actor":"ai-full-dev-bot"}'
Write-Host "===== CANCEL todo 1067 ====="
try {
  $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th/api/todos/1067/status" -Method PATCH -Headers $headers -Body $body1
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
Write-Host ""

# Build JSON body for the new todo (string concat)
$jsonStr = '{"title":"Execute: ' + $execTitle + '","status":"pending","priority":"high","actor":"ai-full-dev-bot","assignee":"ai-full-dev-bot","project":"autosu-studio","site":"https://todo.namnan.co.th","due_date":"2026-08-11","evidence":"' + $execEvid + '"}'

Write-Host "===== POST new todo (Execute) ====="
Write-Host "Title bytes: $([System.Text.Encoding]::UTF8.GetByteCount($execTitle))"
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
