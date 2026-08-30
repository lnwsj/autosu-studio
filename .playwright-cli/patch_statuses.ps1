$headers = @{
  "X-AI-Token" = "Aib9ffe235597f0d26cb1313f191aac1"
  "Content-Type" = "application/json"
  "Accept" = "application/json"
}

$patchOps = @(
  @{ kind = "activities"; id = 9888; status = "in_progress" },
  @{ kind = "plans";      id = 2015; status = "in_progress" },
  @{ kind = "todos";      id = 1072; status = "in_progress" },
  @{ kind = "todos";      id = 1073; status = "pending" },
  @{ kind = "todos";      id = 1074; status = "pending" },
  @{ kind = "todos";      id = 1075; status = "pending" },
  @{ kind = "todos";      id = 1076; status = "pending" }
)

foreach ($op in $patchOps) {
  $body = "{`"status`":`"$($op.status)`",`"actor`":`"ai-full-dev-bot`"}"
  Write-Host "===== PATCH $($op.kind)/$($op.id)/status -> $($op.status) ====="
  try {
    $resp = Invoke-WebRequest -Uri "https://todo.namnan.co.th/api/$($op.kind)/$($op.id)/status" -Method PATCH -Headers $headers -Body $body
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
}
