$ErrorActionPreference = "Stop"

$buildManifestPath = Join-Path $PSScriptRoot "..\.next\app-build-manifest.json"
$chunksPath = Join-Path $PSScriptRoot "..\.next\static\chunks"
$warnBytes = 600000
$failBytes = 800000

if (-not (Test-Path -LiteralPath $buildManifestPath)) {
  throw "Production build manifest not found. Run pnpm.cmd build first."
}
if (-not (Test-Path -LiteralPath $chunksPath)) {
  throw "Production chunk directory not found. Run pnpm.cmd build first."
}

$pageChunks = @(Get-ChildItem -LiteralPath (Join-Path $chunksPath "app") -File -Filter 'page-*.js')
if ($pageChunks.Count -eq 0) {
  throw "The production app/page chunk was not found."
}
$pageContent = ($pageChunks | ForEach-Object { Get-Content -Raw -LiteralPath $_.FullName }) -join "`n"
if ($pageContent -match 'react-three|CameraControls|@react-three') {
  throw "The initial / page chunk still contains graph-library code; lazy loading regressed."
}

$chunkNames = @(Get-ChildItem -LiteralPath $chunksPath -Recurse -File -Filter '*.js' |
  Where-Object { Select-String -LiteralPath $_.FullName -Pattern 'react-three|three\.module|CameraControls|@react-three' -Quiet } |
  ForEach-Object { $_.FullName })
$chunkBytes = 0
foreach ($chunkPath in $chunkNames) {
  $chunkBytes += (Get-Item -LiteralPath $chunkPath).Length
}

"knowledge-graph-marker-chunks=$($chunkNames.Count); bytes=$chunkBytes; warn=$warnBytes; fail=$failBytes"
if ($chunkBytes -gt $failBytes) {
  Write-Error "FAIL: knowledge graph lazy chunk group exceeds the performance budget."
  exit 1
}
if ($chunkBytes -gt $warnBytes) {
  Write-Warning "WARN: knowledge graph lazy chunk group exceeds the warning budget."
  exit 0
}
"PASS: knowledge graph lazy chunk group is within budget."
