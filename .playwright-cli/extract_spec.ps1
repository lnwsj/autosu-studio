$content = Get-Content -Raw -Path "C:\Users\admin\Documents\codex\autosu-studio\.playwright-cli\docs.html"
$match = [regex]::Match($content, 'const spec = (\{.*?\});\s*\n\s*dom_id')
if ($match.Success) {
  $json = $match.Groups[1].Value
  # unescape
  $json = $json -replace '\\u003c', '<' -replace '\\u003e', '>' -replace '\\u0026', '&'
  Add-Content -Path "C:\Users\admin\Documents\codex\autosu-studio\.playwright-cli\spec.json" -Value $json
  Write-Host "Saved to spec.json, length: $($json.Length)"
} else {
  Write-Host "No match found"
}
