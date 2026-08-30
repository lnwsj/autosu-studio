$content = Get-Content -Raw -Path "C:\Users\admin\Documents\codex\autosu-studio\.playwright-cli\docs.html"
$start = $content.IndexOf('const spec = ')
if ($start -ge 0) {
  $specText = $content.Substring($start + 'const spec = '.Length)
  $end = $specText.LastIndexOf('};')
  if ($end -gt 0) {
    $specText = $specText.Substring(0, $end + 2)
    $specText = $specText -replace '\\u003c', '<' -replace '\\u003e', '>' -replace '\\u0026', '&'
    Add-Content -Path "C:\Users\admin\Documents\codex\autosu-studio\.playwright-cli\spec.json" -Value $specText
    Write-Host "Saved to spec.json, length: $($specText.Length)"
  } else {
    Write-Host "End not found"
  }
} else {
  Write-Host "Start not found"
}
