<#
.SYNOPSIS  Deploy a release version to the local production stack, with backup, health check and rollback.
.DESCRIPTION
  1. Records the version that is running now (for rollback)
  2. Takes an encrypted backup (aborts the deploy if the backup fails)
  3. Builds the new images while the old ones keep running
  4. Stops the app and applies the database migrations as their own step. They are all-or-nothing: if one fails, the
     database is as it was
  5. Starts the new version and waits for /api/health, which also checks the database
  If step 4 or 5 fails for any reason, the previous version is started again on the database as it is now. Nothing that
  was entered before the deploy is lost, and no backup is restored.
  Going back to an older version by hand works the same way: a database that is already newer is left as it is.
  On success the deployed version is written to HRFLOW_VERSION in the production env file.
.EXAMPLE   .\deploy.ps1 -Version v1.2.0
#>
param(
    [Parameter(Mandatory)][ValidatePattern('^v\d+\.\d+\.\d+$')][string]$Version,
    [string]$HealthUrl = 'http://localhost/api/health',
    [int]$HealthTimeoutSec = 180
)
. "$PSScriptRoot\_common.ps1"
$ErrorActionPreference = 'Continue'

function Test-Healthy {
    try { return ((Invoke-WebRequest -Uri $HealthUrl -UseBasicParsing -TimeoutSec 5).StatusCode -eq 200) } catch { return $false }
}
function Wait-Healthy([int]$Seconds) {
    $deadline = (Get-Date).AddSeconds($Seconds)
    while ((Get-Date) -lt $deadline) { if (Test-Healthy) { return $true }; Start-Sleep -Seconds 5 }
    return $false
}

# 1. What is running now?
$prev = $null
$appId = (& docker compose --env-file $script:EnvFile -f $script:ComposeFile ps -q app 2>$null)
if ($appId) {
    $img = (& docker inspect --format '{{.Config.Image}}' $appId 2>$null)
    if ($img -match ':(.+)$') { $prev = $Matches[1] }
}
# Not running, for example after an earlier failure: the env file has the last version that was healthy
if (-not $prev -and $script:Cfg['HRFLOW_VERSION'] -match '^v\d+\.\d+\.\d+$') {
    & docker image inspect "hrflow-app:$($script:Cfg['HRFLOW_VERSION'])" *> $null
    if ($LASTEXITCODE -eq 0) { $prev = $script:Cfg['HRFLOW_VERSION'] }
}
Write-Host "Deploying $Version (previous version: $(if ($prev) { $prev } else { 'nothing' }))"

# 2. Backup first (uses the image that is running now)
if ($prev) { $env:HRFLOW_VERSION = $prev }
# Bring the database container in line with the current compose file before backing up (data volume is untouched)
& docker compose --env-file $script:EnvFile -f $script:ComposeFile up -d postgres
if ($LASTEXITCODE -ne 0) { throw 'Could not start the database container; deploy aborted' }
$pgDeadline = (Get-Date).AddSeconds(90)
while ((Get-Date) -lt $pgDeadline) { $st = (& docker inspect --format '{{.State.Health.Status}}' (& docker compose --env-file $script:EnvFile -f $script:ComposeFile ps -q postgres) 2>$null); if ($st -eq 'healthy') { break }; Start-Sleep -Seconds 3 }
try { & "$PSScriptRoot\backup.ps1" } catch { throw "Backup failed, deploy aborted: $($_.Exception.Message)" }
if ($LASTEXITCODE -and $LASTEXITCODE -ne 0) { throw "Backup failed (exit $LASTEXITCODE), deploy aborted" }

# 3. Build the new images (retry: base images and packages come from the internet)
$env:HRFLOW_VERSION = $Version
$built = $false
foreach ($i in 1..3) {
    & docker compose --env-file $script:EnvFile -f $script:ComposeFile build
    if ($LASTEXITCODE -eq 0) { $built = $true; break }
    Write-Warning "Build attempt $i failed; retrying"; Start-Sleep -Seconds 15
}
if (-not $built) { throw "Image build failed; the running version ($prev) was not touched" }

# Only when going back (or deploying the same version again) may the database be newer than the code.
$goingBack = $prev -match '^v\d+\.\d+\.\d+$' -and [version]$Version.Substring(1) -le [version]$prev.Substring(1)

try {
    # 4. Migrate, with the app stopped so that nothing is written in between
    Invoke-Compose stop app
    if ($goingBack) { Invoke-Compose run --rm migrate --allow-newer } else { Invoke-Compose run --rm migrate }

    # 5. Start and check. --no-build: run exactly the images from step 3
    Invoke-Compose up -d --no-build
    if (-not (Wait-Healthy $HealthTimeoutSec)) { throw "it did not become healthy within $HealthTimeoutSec s" }
} catch {
    Write-Warning "$Version failed: $($_.Exception.Message)"
    & docker compose --env-file $script:EnvFile -f $script:ComposeFile logs --tail 40 app
    if (-not $prev) { exit 1 }
    Write-Warning "Rolling back to $prev. The database stays as it is; nothing is restored."
    $env:HRFLOW_VERSION = $prev
    # --no-build: never build new code under the old version's name
    & docker compose --env-file $script:EnvFile -f $script:ComposeFile up -d --no-build
    if ($LASTEXITCODE -eq 0 -and (Wait-Healthy 120)) { Write-Warning "Rolled back to $prev and healthy. The failed release was $Version." }
    else {
        & docker compose --env-file $script:EnvFile -f $script:ComposeFile logs --tail 40 app
        Write-Warning "The rollback did not become healthy either. See 'If the rollback fails' in deploy/prod/RUNBOOK.md before restoring a backup."
    }
    exit 1
}

$content = Get-Content $script:EnvFile -Raw
if ($content -match '(?m)^HRFLOW_VERSION=') { $content = [regex]::Replace($content, '(?m)^HRFLOW_VERSION=.*$', "HRFLOW_VERSION=$Version") }
else { $content = $content.TrimEnd() + "`nHRFLOW_VERSION=$Version`n" }
[System.IO.File]::WriteAllText($script:EnvFile, $content)
Write-Host "Deployed $Version and healthy."
exit 0
