$utf8Bom = New-Object System.Text.UTF8Encoding($true)
$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Content-Type" = "application/json"
  "Accept" = "application/json"
}

function Build-Thai([int[]]$codes) {
  $sb = New-Object System.Text.StringBuilder
  foreach ($c in $codes) { [void]$sb.Append([char]$c) }
  return $sb.ToString()
}

# Build proper Thai content for Execute todo
$execTitle = Build-Thai @(0x0E17, 0x0E33) + " change " + (Build-Thai @(0x0E40, 0x0E25, 0x0E47, 0x0E01, 0x4D, 0x4D)) + " from Analyze"
$execEvid = Build-Thai @(0x0E17, 0x0E33) + " change " + (Build-Thai @(0x0E40, 0x0E25, 0x0E47, 0x0E01, 0x4D, 0x4D)) + ": " + (Build-Thai @(0x0E41, 0x0E01, 0x0E48)) + " import, " + (Build-Thai @(0x0E41, 0x0E01, 0x0E48)) + " type, " + (Build-Thai @(0x0E41, 0x0E01, 0x0E48)) + " config, " + (Build-Thai @(0x0E41, 0x0E01, 0x0E48)) + " test failures, " + (Build-Thai @(0x0E40, 0x0E1E, 0x0E34, 0x0E48, 0x0E21)) + " " + (Build-Thai @(0x0E40, 0x0E2D, 0x0E07, 0x0E01, 0x0E32, 0x0E23))

$json = @{
  title = "Execute: $execTitle"
  evidence = $execEvid
} | ConvertTo-Json -Depth 10 -Compress

Write-Host "===== PATCH todo 1067 ====="
try {
  $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th/api/todos/1067" -Method PATCH -Headers $headers -Body $json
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
