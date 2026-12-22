#Requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [Alias('Cmd')]
    [string[]]$Command,
    [string]$WorkingDir = (Get-Location).Path
)

$ErrorActionPreference = 'Stop'
$results = @()

Write-Host '=== SelfStack Verification Gate ==='
Write-Host ('WorkingDir: ' + $WorkingDir)

Push-Location -Path $WorkingDir
try {
    # 1. Run each verification command sequentially
    foreach ($cmdText in $Command) {
        if ([string]::IsNullOrWhiteSpace($cmdText)) { continue }
        Write-Host ''
        Write-Host ('[RUN] ' + $cmdText)
        $global:LASTEXITCODE = 0
        $sw = [Diagnostics.Stopwatch]::StartNew()
        cmd.exe /d /c $cmdText
        $exitCode = $LASTEXITCODE
        $sw.Stop()
        $elapsed = '{0:N1}s' -f $sw.Elapsed.TotalSeconds

        if ($exitCode -ne 0) {
            Write-Host ('[FAIL] Exit {0} ({1}): {2}' -f $exitCode, $elapsed, $cmdText) -ForegroundColor Red
            Write-Host ''
            Write-Host 'VERIFICATION GATE FAILED.' -ForegroundColor Red
            exit $exitCode
        }
        Write-Host ('[PASS] Exit 0 ({0}): {1}' -f $elapsed, $cmdText) -ForegroundColor Green
        $results += [PSCustomObject]@{ Command = $cmdText; Status = 'PASS'; Exit = 0; Time = $elapsed }
    }

    # 2. Quick secret-pattern scan on tracked/modified files (fallback: current directory files)
    $p1 = 'sk-' + '[A-Za-z0-9]{16,}'
    $p2 = 'ghp_' + '[A-Za-z0-9]{16,}'
    $p3 = 'AI' + 'za[0-9A-Za-z\-_]{20,}'
    $p4 = 'AK' + 'IA[0-9A-Z]{16}'
    $p5 = '-----BEGIN ' + '(RSA |EC |OPENSSH |PRIVATE )?KEY'
    $secretPattern = '({0}|{1}|{2}|{3}|{4})' -f $p1, $p2, $p3, $p4, $p5

    $scanTargets = @()
    $isGit = $false
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = 'Continue'
    cmd.exe /d /c 'git rev-parse --is-inside-work-tree >nul 2>&1'
    $gitExit = $LASTEXITCODE
    $ErrorActionPreference = $prevEap
    if ($gitExit -eq 0) {
        $isGit = $true
        $gitFiles = @(git ls-files --cached --others --exclude-standard 2>$null)
        foreach ($gf in $gitFiles) {
            if ($gf -and (Test-Path -Path $gf -PathType Leaf)) {
                $scanTargets += $gf
            }
        }
    }
    if (-not $isGit) {
        $scanTargets = @(Get-ChildItem -Recurse -File -Force | Where-Object { $_.FullName -notmatch '[\\/]\.git[\\/]' } | ForEach-Object { $_.FullName })
    }

    $secretHits = @()
    foreach ($st in $scanTargets) {
        $hit = Select-String -Path $st -Pattern $secretPattern -ErrorAction SilentlyContinue
        if ($hit) { $secretHits += $st }
    }

    if ($secretHits.Count -gt 0) {
        Write-Host ''
        Write-Host ('[FAIL] Secret scan matched: ' + ($secretHits -join ', ')) -ForegroundColor Red
        Write-Host 'VERIFICATION GATE FAILED.' -ForegroundColor Red
        exit 1
    }
    $scanLabel = if ($isGit) { 'secret scan ({0} git files)' -f $scanTargets.Count } else { 'secret scan ({0} files)' -f $scanTargets.Count }
    Write-Host ''
    Write-Host ('[PASS] ' + $scanLabel + ' - 0 matches') -ForegroundColor Green
    $results += [PSCustomObject]@{ Command = $scanLabel; Status = 'PASS'; Exit = 0; Time = '-' }

    # 3. Print SESSION.md-ready PASS summary block
    $ts = (Get-Date).ToUniversalTime().ToString('yyyy-MM-dd HH:mm UTC')
    Write-Host ''
    Write-Host '--- Paste into .ai/SESSION.md ---'
    Write-Host ('- **Verified:** ' + $ts)
    $resultCount = $results.Count
    Write-Host ('- **Outcome:** PASS ({0} checks)' -f $resultCount)
    foreach ($r in $results) {
        Write-Host ('  - {0} -> PASS (exit {1}, {2})' -f $r.Command, $r.Exit, $r.Time)
    }
    Write-Host '---------------------------------'
    exit 0
} finally {
    Pop-Location
}
