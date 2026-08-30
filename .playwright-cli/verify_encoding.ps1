$bytes = [System.IO.File]::ReadAllBytes("C:\Users\admin\Documents\codex\autosu-studio\.playwright-cli\activity_payload.json")
$content = [System.Text.Encoding]::UTF8.GetString($bytes)
Write-Host "Content length: $($content.Length)"
Write-Host "First 200 chars: $($content.Substring(0, [Math]::Min(200, $content.Length)))"
Write-Host "Bytes preview:"
$preview = $bytes[0..([Math]::Min(80, $bytes.Length - 1))]
foreach ($b in $preview) { Write-Host -NoNewline ("{0:X2} " -f $b) }
Write-Host ""
