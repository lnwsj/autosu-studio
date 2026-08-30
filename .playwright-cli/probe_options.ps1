$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Content-Type" = "application/json"
  "Accept" = "application/json"
}
$methods = @("OPTIONS")
foreach ($m in $methods) {
  Write-Host "===== $m /api/activities ====="
  try {
    $req = [System.Net.HttpWebRequest]::Create("https://todo.namnan.co.th/api/activities")
    $req.Method = $m
    $req.Headers.Add("X-AI-Token", "Aib9ffe235597f0d26cb1313f191aac1")
    $req.Accept = "application/json"
    $resp = $req.GetResponse()
    Write-Host "HTTP_STATUS:$($resp.StatusCode)"
    foreach ($h in $resp.Headers.AllKeys) {
      Write-Host "$h : $($resp.Headers[$h])"
    }
    $reader = New-Object System.IO.StreamReader($resp.GetResponseStream())
    Write-Host $reader.ReadToEnd()
  } catch {
    Write-Host "ERROR:$($_.Exception.Message)"
  }
  Write-Host ""
}
