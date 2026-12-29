<#
.SYNOPSIS  Starts a clean, private test copy of HRFlow and the Support service for any branch, on demand.
.DESCRIPTION
  start    1. asks for a branch (Enter = main), then downloads exactly that branch into <Root>\src
           2. makes the test passwords and keys once, in <Root>\test.env, and adds any new one a branch needs
           3. builds the images; Docker reuses the Python and Node packages while their package lists are unchanged
           4. starts everything on PostgreSQL with an empty database, adds made-up people and checks that it answers
  stop     Stops the test copy and keeps its data (start again with: start -KeepData).
  status   Shows which branch is running and its containers.
  remove   Deletes the test copy completely: containers, test database, images, downloaded code and test passwords.

  Self-contained: needs only Git and Docker Desktop, and may be copied and run from any folder. It uses the stack in
  deploy/test/ of the chosen branch, under its own name (hrflow-verify), ports and images, so it does not disturb
  production or the stack started by deploy/test/up.sh. It never reads a .env file of production or of development.
  Your own test settings, such as LOG_LEVEL=DEBUG, go in <Root>\settings.env, one NAME=value per line. SUPPORT_* names
  go to the Support service and all others to HRFlow. Never put a production value there.
  Only pushed commits are used, or with -Source Local the commits of your own checkout; uncommitted edits never are.
.EXAMPLE   .\deploy\local\test-env.ps1
.EXAMPLE   .\deploy\local\test-env.ps1 start -Branch feat/my-feature
.EXAMPLE   .\deploy\local\test-env.ps1 start -Branch my-unpushed-branch -Source Local
.EXAMPLE   .\deploy\local\test-env.ps1 start -Branch main -Fresh
#>
param(
    [Parameter(Position = 0)][ValidateSet('start', 'stop', 'status', 'remove')][string]$Command = 'start',
    [string]$Branch,
    [ValidateSet('GitHub', 'Local')][string]$Source = 'GitHub',
    [string]$LocalRepo,
    [string]$Repository = 'https://github.com/ahmedezzat85/hrflow.git',
    [string]$Root = 'D:\services\hrflow-verify',
    [switch]$Fresh,
    [switch]$KeepData,
    [switch]$NoBrowser
)
# Git and Docker write progress to stderr, so exit codes are checked explicitly instead of stopping on stderr.
$ErrorActionPreference = 'Continue'

$Project = 'hrflow-verify'
$Root = [System.IO.Path]::GetFullPath($Root).TrimEnd('\')
$Src = Join-Path $Root 'src'
$EnvFile = Join-Path $Root 'test.env'
$SettingsFile = Join-Path $Root 'settings.env'
$InfoFile = Join-Path $Root 'current.txt'
$BuildLog = Join-Path $Root 'build.log'
$Marker = Join-Path $Root '.hrflow-verify'
$TestDir = Join-Path $Src 'deploy\test'
$ComposeFile = Join-Path $TestDir 'compose.verify.yml'
$SettingsCompose = Join-Path $TestDir 'compose.settings.yml'
# Port in deploy/test/compose.yml -> port of this copy. Both stacks can then exist side by side.
$Ports = [ordered]@{ '58080' = '28080'; '58081' = '28081'; '58082' = '28082'; '58443' = '28443' }
$HrflowUrl = 'https://hrflow.demo.localhost:28443'
$SupportUrl = 'https://support.demo.localhost:28443'

function Stop-Script([string]$Message) { Write-Host "STOPPED: $Message" -ForegroundColor Red; exit 1 }
function Write-Step([string]$Message) { Write-Host "`n== $Message" -ForegroundColor Cyan }
function Write-Text([string]$Path, [string]$Text) {
    [System.IO.File]::WriteAllText($Path, $Text, (New-Object System.Text.UTF8Encoding($false)))
}

function Invoke-Compose {
    # -p always names this project, so nothing here can address another stack.
    $files = @('-f', $ComposeFile)
    if (Test-Path $SettingsCompose) { $files += '-f', $SettingsCompose }
    & docker compose -p $Project @files --env-file $EnvFile @args
}

function Assert-Tools {
    foreach ($tool in 'git', 'docker') {
        if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { Stop-Script "$tool is not installed or not on PATH." }
    }
    & docker info --format '{{.ServerVersion}}' | Out-Null
    if ($LASTEXITCODE) { Stop-Script 'Docker is not running. Start Docker Desktop and try again.' }
}

function Assert-OwnFolder {
    # The script deletes files under $Root, so it accepts only a new or empty folder, or one it made itself.
    if ($Root.Length -le 3) { Stop-Script "-Root must be a folder, not a drive: $Root" }
    if (Test-Path $Marker) { return }
    if ((Test-Path $Root) -and (Get-ChildItem $Root -Force | Select-Object -First 1)) {
        Stop-Script "$Root is not empty and was not made by this script. Choose another -Root."
    }
    New-Item -ItemType Directory -Force $Root | Out-Null
    Write-Text $Marker "Made by deploy/local/test-env.ps1. Everything in this folder is test data and can be deleted.`n"
}

function Remove-Code {
    if (-not (Test-Path $Src)) { return }
    Remove-Item $Src -Recurse -Force
    if (Test-Path $Src) { Stop-Script "Could not delete $Src. Close programs that use it and try again." }
}

function Get-LocalRepository {
    $start = if ($LocalRepo) { $LocalRepo } else { $PSScriptRoot }
    $top = (& git -C $start rev-parse --show-toplevel)
    if ($LASTEXITCODE -or -not $top) { Stop-Script "-Source Local needs your checkout: add -LocalRepo <folder>." }
    return $top
}

function Get-Code {
    if (-not $Branch) {
        $answer = Read-Host 'Branch to test [main]'
        $script:Branch = if ($answer.Trim()) { $answer.Trim() } else { 'main' }
    }
    & git check-ref-format --branch $Branch | Out-Null
    if ($LASTEXITCODE) { Stop-Script "'$Branch' is not a valid branch name." }

    $from = if ($Source -eq 'Local') { Get-LocalRepository } else { $Repository }
    Write-Step "Getting $Branch from $from"
    if ($Fresh) { Remove-Code }
    if (-not (Test-Path (Join-Path $Src '.git'))) {
        Remove-Code
        # Keep Linux line endings: the files run inside Linux containers.
        & git -c init.defaultBranch=main init -q $Src
        if ($LASTEXITCODE) { Stop-Script 'git init failed.' }
        & git -C $Src config core.autocrlf false
        & git -C $Src config core.longpaths true
    }
    & git -C $Src fetch -q --no-tags --depth 1 $from "+refs/heads/${Branch}:refs/verify/target"
    if ($LASTEXITCODE) { Stop-Script "Branch '$Branch' was not found in $from (or it could not be reached)." }
    & git -C $Src checkout -q --force --detach refs/verify/target
    if ($LASTEXITCODE) { Stop-Script 'git checkout failed.' }
    & git -C $Src clean -ffdxq
    if ($LASTEXITCODE) { Stop-Script 'git clean failed.' }
    $script:Commit = (& git -C $Src log -1 --format='%h %s')
    Write-Host "Code: $Branch at $Commit"
}

function New-Secret([string]$Name) {
    $bytes = New-Object byte[] 32
    $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes) } finally { $rng.Dispose() }
    $text = [Convert]::ToBase64String($bytes).Replace('+', '-').Replace('/', '_')
    # An encryption key (Fernet) keeps its padding; passwords go into addresses, so they must not have it.
    if ($Name -match 'TOKEN_KEY|ENCRYPTION_KEY') { return $text }
    return $text.TrimEnd('=')
}

function Set-Stack {
    $original = Join-Path $TestDir 'compose.yml'
    if (-not (Test-Path $original)) { Stop-Script "$Branch has no deploy/test/compose.yml. It is older than the test stack." }
    $text = [System.IO.File]::ReadAllText($original)

    # Own project name, image names and ports.
    $text = $text.Replace('hrflow-m1test', $Project)
    foreach ($port in $Ports.Keys) { $text = $text.Replace($port, $Ports[$port]) }
    Write-Text $ComposeFile $text

    # Test passwords and keys: made once and reused. A setting that is new in this branch is added here.
    $known = @{}
    if (Test-Path $EnvFile) {
        foreach ($line in [System.IO.File]::ReadAllLines($EnvFile)) { if ($line -match '^([A-Z0-9_]+)=') { $known[$Matches[1]] = $true } }
    } else {
        Write-Text $EnvFile "# Test copy only. Random values made by deploy/local/test-env.ps1; not used anywhere else.`n"
    }
    $needed = [regex]::Matches($text, '\$\{([A-Z0-9_]+)') | ForEach-Object { $_.Groups[1].Value } | Sort-Object -Unique
    foreach ($name in $needed) {
        if ($name -notlike 'TEST_*') { Stop-Script "deploy/test/compose.yml asks for $name. Only TEST_* settings may be filled in." }
        if (-not $known[$name]) {
            [System.IO.File]::AppendAllText($EnvFile, "$name=$(New-Secret $name)`n")
            Write-Host "Made a test value for $name"
        }
    }
    Add-OwnSettings
    Assert-Isolated
    Add-DownloadCache
}

function Add-OwnSettings {
    if (-not (Test-Path $SettingsFile)) {
        Write-Text $SettingsFile "# Your own settings for the test copy, one NAME=value per line. Names: config/settings.toml.`n# Test values only, never one from production.`n"
        return
    }
    $own = [ordered]@{ hrflow = @(); support = @() }
    $values = [ordered]@{}
    foreach ($line in [System.IO.File]::ReadAllLines($SettingsFile)) {
        if ($line -match '^\s*(#|$)') { continue }
        if ($line -notmatch '^\s*([A-Z][A-Z0-9_]*)=(.*)$') { Stop-Script "settings.env has a line that is not NAME=value." }
        $name = $Matches[1]; $values[$name] = $Matches[2].Trim()
        # These could connect the test copy to another database, or carry the key of another environment.
        if ($name -match 'DATABASE_URL$|^(POSTGRES|SQLITE|BACKUP|TEST)_|^(DB_TYPE|SECRET_KEY|TOKEN_ENCRYPTION_KEY)$') {
            Stop-Script "$name may not be set in settings.env: the test copy always uses its own database and keys."
        }
        $target = if ($name -like 'SUPPORT_*') { 'support' } else { 'hrflow' }
        $own[$target] += $name
    }
    if (-not $values.Count) { return }

    # Compose reads the values from these files, which stay outside the build folder so they never enter an image. The
    # settings that the stack sets itself (addresses, database, fake Google) win over them.
    $config = ((Invoke-Compose config --format json) -join "`n") | ConvertFrom-Json
    if (-not $config) { Stop-Script 'The compose file of this branch is not valid.' }
    $yaml = "services:`n"
    foreach ($target in $own.Keys) {
        if (-not $own[$target].Count) { continue }
        $file = Join-Path $Root "settings.$target.env"
        Write-Text $file (($own[$target] | ForEach-Object { "$_=$($values[$_])" }) -join "`n")
        foreach ($service in $target, "$target-worker") {
            if (-not $config.services.$service) { continue }
            $yaml += "  ${service}:`n    env_file:`n      - path: '$($file.Replace('\', '/'))'`n        format: raw`n"
        }
        $fixed = $config.services.$target.environment.PSObject.Properties.Name
        foreach ($name in $own[$target]) {
            if ($fixed -contains $name) { Write-Warning "$name in settings.env is ignored: the test stack sets it." } else { Write-Host "Your setting: $name" }
        }
    }
    Write-Text $SettingsCompose $yaml
}

function Assert-Isolated {
    # The branch decides what runs, so check the final result before anything starts.
    $json = (Invoke-Compose config --format json) -join "`n"
    if ($LASTEXITCODE) { Stop-Script 'The compose file of this branch is not valid.' }
    $config = $json | ConvertFrom-Json
    if ($config.name -ne $Project) { Stop-Script "Unexpected project name $($config.name)." }
    foreach ($entry in $config.services.PSObject.Properties) {
        $service = $entry.Value
        if ($service.container_name) { Stop-Script "$($entry.Name) sets a fixed container name." }
        if ($service.build -and $service.image -notlike "$Project-*") { Stop-Script "$($entry.Name) would build the image $($service.image)." }
        if ($service.privileged -or $service.network_mode -eq 'host') { Stop-Script "$($entry.Name) asks for host access." }
        foreach ($port in $service.ports) {
            if ($port.host_ip -ne '127.0.0.1' -or $Ports.Values -notcontains [string]$port.published) {
                Stop-Script "$($entry.Name) publishes port $($port.host_ip):$($port.published). Add it to `$Ports in this script."
            }
        }
        foreach ($volume in $service.volumes) {
            if ($volume.type -eq 'bind') {
                $path = [System.IO.Path]::GetFullPath($volume.source)
                if (-not $path.StartsWith("$Src\", [StringComparison]::OrdinalIgnoreCase)) { Stop-Script "$($entry.Name) opens a folder outside the test copy: $path" }
            }
        }
    }
    foreach ($kind in 'volumes', 'networks') {
        if (-not $config.$kind) { continue }
        foreach ($entry in $config.$kind.PSObject.Properties) {
            if ($entry.Value.external -or $entry.Value.name -notlike "${Project}_*") { Stop-Script "$kind '$($entry.Name)' belongs to another stack." }
        }
    }
}

function Add-DownloadCache {
    # In the downloaded copy only: keep pip and npm downloads in a Docker cache that all branches share. Without it a
    # dropped connection or a changed package list downloads every package again. The packages installed are the same.
    $python = 'RUN --mount=type=cache,id=hrflow-verify-pip,target=/root/.cache/pip env -u PIP_NO_CACHE_DIR pip install --retries 10 --timeout 60 '
    $node = 'RUN --mount=type=cache,id=hrflow-verify-npm,target=/root/.npm npm ci --prefer-offline '
    foreach ($name in 'deploy\prod\Dockerfile.app', 'deploy\prod\Dockerfile.web', 'support\Dockerfile') {
        $path = Join-Path $Src $name
        if (-not (Test-Path $path)) { continue }
        $text = [System.IO.File]::ReadAllText($path)
        $text = [regex]::Replace($text, '(?m)^RUN pip install ', $python)
        $text = [regex]::Replace($text, '(?m)^RUN npm ci\b ?', $node)
        Write-Text $path $text
    }
}

function Build-Images {
    # Package sites are sometimes slow or drop a download. Finished downloads and steps are kept, so a retry continues.
    foreach ($try in 1..3) {
        # cmd writes the log as it is; PowerShell 5 would turn Docker's progress lines into error records.
        & cmd.exe /d /c "docker compose -p $Project -f `"$ComposeFile`" --env-file `"$EnvFile`" --progress plain build > `"$BuildLog`" 2>&1"
        if ($LASTEXITCODE -eq 0) { return }
        Write-Warning "Build attempt $try of 3 failed. Last lines:"
        Get-Content $BuildLog -Tail 15 | Write-Host
    }
    Stop-Script "The build failed three times. Full log: $BuildLog"
}

function Test-Url([string]$Url) {
    # curl.exe is part of Windows. -k: the test front door has a throwaway certificate.
    $name = ([uri]$Url).Host; $port = ([uri]$Url).Port
    $code = (& curl.exe -k -s -o NUL -w '%{http_code}' --max-time 10 --resolve "${name}:${port}:127.0.0.1" $Url)
    if ($code -ne '200') { Stop-Script "$Url answered $code. See: docker compose -p $Project logs" }
    Write-Host "OK: $Url"
}

function Add-People {
    Invoke-Compose exec -T hrflow python scripts/bootstrap_admin.py --email test.admin@example.test --name 'Test Admin'
    if ($LASTEXITCODE) { Stop-Script 'Could not add the test administrator.' }
    $people = Join-Path $TestDir 'app_person.py'
    if (Test-Path $people) {
        # cmd passes the file unchanged; a PowerShell pipe would change its encoding.
        & cmd.exe /d /c "docker compose -p $Project -f `"$ComposeFile`" --env-file `"$EnvFile`" exec -T hrflow python - < `"$people`""
        if ($LASTEXITCODE) { Stop-Script 'Could not add the made-up people.' }
    }
}

function Start-TestEnv {
    Assert-Tools
    Assert-OwnFolder
    $free = [math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB, 1)
    if ($free -lt 2) { Write-Warning "Only $free GB of memory is free. Close other programs first; production shares this PC." }

    Get-Code
    Set-Stack

    Write-Step 'Stopping the previous test copy'
    if ($KeepData) { Invoke-Compose down --remove-orphans } else { Invoke-Compose down --remove-orphans --volumes }
    if ($LASTEXITCODE) { Stop-Script 'Could not stop the previous test copy.' }

    Write-Step 'Building (the first time takes several minutes; later runs reuse the packages)'
    $timer = [System.Diagnostics.Stopwatch]::StartNew()
    Build-Images
    Write-Host ("Built in {0:n0} seconds" -f $timer.Elapsed.TotalSeconds)

    Write-Step 'Starting'
    Invoke-Compose --progress quiet up -d --wait --wait-timeout 300
    if ($LASTEXITCODE) {
        Invoke-Compose ps --all
        if ($KeepData) { Write-Host 'With -KeepData the old test database may not fit this branch. Try again without it.' }
        Stop-Script "Some containers did not start. See: docker compose -p $Project logs"
    }
    Add-People

    Write-Step 'Checking'
    Test-Url "$HrflowUrl/api/health"
    Test-Url "$HrflowUrl/"
    Test-Url "$SupportUrl/api/health/ready"
    Write-Text $InfoFile "$Branch at $Commit, started $(Get-Date -Format 'yyyy-MM-dd HH:mm')`n"
    # Older builds of this project only.
    & docker image prune -f --filter "label=com.docker.compose.project=$Project" | Out-Null

    Write-Host "`nREADY: $Branch at $Commit" -ForegroundColor Green
    Write-Host "  HRFlow                      $HrflowUrl"
    Write-Host "  Contracts and Support Desk  $SupportUrl"
    Write-Host '  On the fake Google page press a person''s button (older branches: type the email). No password:'
    Write-Host '    test.admin@example.test   everything'
    Write-Host '    test.agent@example.test   Contracts and Support Desk only'
    Write-Host '  The browser warns about the certificate. That is expected here: choose Advanced, then Continue.'
    Write-Host '  Stop it with: test-env.ps1 stop'
    if (-not $NoBrowser) { Start-Process $HrflowUrl }
}

function Assert-Started {
    if (-not ((Test-Path $Marker) -and (Test-Path $ComposeFile) -and (Test-Path $EnvFile))) { Stop-Script "There is no test copy in $Root yet. Run: test-env.ps1 start" }
}

switch ($Command) {
    'start' { Start-TestEnv }
    'stop' {
        Assert-Tools; Assert-Started
        Invoke-Compose down
        if ($LASTEXITCODE) { Stop-Script 'Could not stop the test copy.' }
        Write-Host 'Stopped. The test data is kept; use "start -KeepData" to continue with it.'
    }
    'status' {
        Assert-Tools; Assert-Started
        if (Test-Path $InfoFile) { Write-Host "Last started: $([System.IO.File]::ReadAllText($InfoFile).Trim())" }
        Invoke-Compose ps --all
    }
    'remove' {
        Assert-Tools; Assert-Started
        Invoke-Compose down --volumes --remove-orphans --rmi local
        if ($LASTEXITCODE) { Stop-Script 'Could not remove the containers, so the folder was kept.' }
        foreach ($name in 'app', 'web', 'support') { & docker image rm "$Project-${name}:local" 2>&1 | Out-Null }
        Remove-Code
        Remove-Item $EnvFile, $SettingsFile, "$Root\settings.hrflow.env", "$Root\settings.support.env", $InfoFile, $BuildLog, $Marker -Force -ErrorAction SilentlyContinue
        if (-not (Get-ChildItem $Root -Force | Select-Object -First 1)) { Remove-Item $Root -Force }
        Write-Host 'Removed.'
        $global:LASTEXITCODE = 0
    }
}
exit 0
