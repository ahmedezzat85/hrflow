<#
.SYNOPSIS  Try a working copy of HRFlow on a private copy of the production data, in one command.
.DESCRIPTION
  1. Copies the local settings the copy lacks (.env, fe\config.js, secrets\) from another copy. Git does not carry them.
  2. Installs the frontend packages when they are missing.
  3. Runs prod-copy.ps1 refresh (production is only read; see its help).
  4. Starts the backend on the copy in a new window, and the frontend here (Ctrl+C to stop).
  The code that runs is whatever the working copy has checked out; this script switches nothing.
.PARAMETER Repo          The working copy to run (clone or worktree). Default: the one holding this script.
.PARAMETER SettingsFrom  A copy that already has .env. Default: a parent folder, or a folder named hrflow beside one.
.PARAMETER SkipRefresh   Keep the data copy already made.
.PARAMETER Cleanup       Remove the data copy and its files, and stop there.
.EXAMPLE   .\deploy\local\rehearse.ps1
.EXAMPLE   .\deploy\local\rehearse.ps1 -Repo D:\work\hrflow-other
.EXAMPLE   .\deploy\local\rehearse.ps1 -Cleanup
#>
param(
    [string]$Repo = (Join-Path $PSScriptRoot '..\..'),
    [string]$SettingsFrom = '',
    [switch]$SkipRefresh,
    [switch]$Cleanup
)
$ErrorActionPreference = 'Stop'

$Repo = (Resolve-Path $Repo).Path
$ProdCopy = Join-Path $Repo 'deploy\local\prod-copy.ps1'
if (-not (Test-Path $ProdCopy)) { throw "Not a HRFlow working copy: $Repo" }

if ($Cleanup) {
    & $ProdCopy reset -IncludeFiles
    Write-Host "Settings copied into $Repo (.env, fe\config.js, secrets\) stay: delete that copy when you no longer need it."
    return
}

function Find-Settings {
    $dir = Split-Path $Repo -Parent
    while ($dir) {
        foreach ($candidate in $dir, (Join-Path $dir 'hrflow')) {
            if ($candidate -ne $Repo -and (Test-Path (Join-Path $candidate '.env')) -and (Test-Path (Join-Path $candidate 'be'))) { return $candidate }
        }
        $dir = Split-Path $dir -Parent
    }
    throw "No copy with a .env found near $Repo. Pass -SettingsFrom <folder of a copy that runs>."
}

$missing = @('.env', 'fe\config.js', 'secrets') | Where-Object { -not (Test-Path (Join-Path $Repo $_)) }
if ($missing) {
    $source = if ($SettingsFrom) { (Resolve-Path $SettingsFrom).Path } elseif ($missing -contains '.env' -or $missing -contains 'fe\config.js') { Find-Settings } else { $null }
    foreach ($item in $missing) {
        if ($source -and (Test-Path (Join-Path $source $item))) {
            Copy-Item (Join-Path $source $item) (Join-Path $Repo $item) -Recurse
            Write-Host "Copied $item from $source"
        }
    }
    foreach ($item in '.env', 'fe\config.js') {
        if (-not (Test-Path (Join-Path $Repo $item))) { throw "$item is missing. Pass -SettingsFrom <folder of a copy that has it>." }
    }
}

$fe = Join-Path $Repo 'fe'
if (-not (Test-Path (Join-Path $fe 'node_modules'))) {
    Push-Location $fe
    try { npm ci; if ($LASTEXITCODE) { throw "npm ci failed (exit $LASTEXITCODE)" } } finally { Pop-Location }
}

if (-not $SkipRefresh) { & $ProdCopy refresh }

Write-Host 'Starting the backend on the copy in a new window (close it or press Ctrl+C there to stop).'
Start-Process (Get-Process -Id $PID).Path -ArgumentList '-NoExit', '-ExecutionPolicy', 'Bypass', '-File', "`"$ProdCopy`"", 'run'
Write-Host 'Starting the frontend here. Open the address it prints and sign in.'
Push-Location $fe
try { npm run dev } finally { Pop-Location }
