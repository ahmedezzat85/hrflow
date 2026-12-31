<#
.SYNOPSIS  Run your local checkout against a private copy of the production database and files.
.DESCRIPTION
  refresh  Copies production into a local PostgreSQL container and applies this checkout's migrations:
             1. pg_dump of the production database (read only; the same way backup.ps1 does it)
             2. restore into a fresh database in the container "hrflow-local-pg" (127.0.0.1:5434)
             3. revoke every copied sign-in session
             4. alembic upgrade head with this checkout (a rehearsal of the next production deploy)
             5. mirror the production documents folder into <LocalRoot>\documents
           Production is never written to. Each refresh replaces the previous copy completely.
  run      Starts the backend (uvicorn) on the copy. Your .env stays as it is: the database, files root,
           session cookie name and Sheets export are overridden for this process only.
  migrate-files  Runs scripts/migrate_file_layout.py (the one-time DOC-ID-1 file renaming) on the copy only: a dry run
           by default, -Apply to write, -Only subscriptions for the subscription pass. Reports go to
           <LocalRoot>\documents\_meta\migrations. Production is not touched.
  status   Shows the container and when the copy was taken.
  reset    Removes the container and its database volume (add -IncludeFiles to delete the files copy too).

  The copy contains real personal and financial data. It stays on this PC, outside the repository.
.EXAMPLE   .\deploy\local\prod-copy.ps1 refresh
.EXAMPLE   .\deploy\local\prod-copy.ps1 run
.EXAMPLE   .\deploy\local\prod-copy.ps1 migrate-files -Apply
#>
param(
    [Parameter(Mandatory, Position = 0)][ValidateSet('refresh', 'run', 'migrate-files', 'status', 'reset')][string]$Command,
    [string]$LocalRoot = 'D:\services\hrflow-local',
    [string]$ProdDocuments = 'D:\services\hrflow-prod\data\documents',
    [int]$DbPort = 5434,
    [int]$ApiPort = 5000,
    [switch]$SkipFiles,
    [switch]$NoReload,
    [switch]$IncludeFiles,
    [switch]$Apply,
    [ValidateSet('', 'subscriptions')][string]$Only = ''
)
$ErrorActionPreference = 'Stop'

$Container = 'hrflow-local-pg'
$Volume = 'hrflow-local-pgdata'
$DbName = 'hrflow'
$DbUser = 'hrflow_app'
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot '..\..')).Path
$BeDir = Join-Path $RepoRoot 'be'
$PasswordFile = Join-Path $LocalRoot 'pg-password.txt'
$InfoFile = Join-Path $LocalRoot 'last-refresh.txt'
$LocalDocuments = Join-Path $LocalRoot 'documents'

function Invoke-Native([string]$What) {
    # Runs the native command passed as a script block in $args[0] and fails on a non-zero exit code.
    & $args[0]
    if ($LASTEXITCODE) { throw "$What failed (exit $LASTEXITCODE)" }
}

function Get-Python {
    # The nearest .venv above the working copy, so a clone or a worktree finds the same one
    $dir = Split-Path $RepoRoot -Parent
    while ($dir) {
        $venv = Join-Path $dir '.venv\Scripts\python.exe'
        if (Test-Path $venv) { return $venv }
        $dir = Split-Path $dir -Parent
    }
    return 'python'
}

function Get-ProdPostgres {
    $id = (& docker ps -q --filter 'label=com.docker.compose.project=hrflow-prod' --filter 'label=com.docker.compose.service=postgres')
    if (-not $id) { throw 'The production database container (hrflow-prod / postgres) is not running.' }
    return ($id | Select-Object -First 1)
}

function Get-ContainerState {
    $state = (& docker ps -a --filter "name=^/$Container$" --format '{{.State}}')
    if ($state) { return $state } else { return $null }
}

function Get-DbPassword {
    if (-not (Test-Path $PasswordFile)) { throw "No local copy yet. Run: .\deploy\local\prod-copy.ps1 refresh" }
    return (Get-Content $PasswordFile -Raw).Trim()
}

function Get-DatabaseUrl { return "postgresql://${DbUser}:$(Get-DbPassword)@127.0.0.1:$DbPort/$DbName" }

function Wait-LocalPostgres {
    # TCP check on purpose: during first-time initialisation PostgreSQL listens on the socket only.
    $deadline = (Get-Date).AddSeconds(90)
    while ((Get-Date) -lt $deadline) {
        & docker exec $Container pg_isready -h 127.0.0.1 -U postgres *> $null
        if ($LASTEXITCODE -eq 0) { return }
        Start-Sleep -Seconds 2
    }
    throw "Local PostgreSQL ($Container) did not become ready."
}

function Start-LocalPostgres([string]$Image) {
    # Without its password file the old copy cannot be reached: replace it (the refresh replaces the data anyway).
    if (-not (Test-Path $PasswordFile)) {
        if (Get-ContainerState) { Invoke-Native 'docker rm' { docker rm -f $Container | Out-Null } }
        & docker volume rm $Volume *> $null
        $global:LASTEXITCODE = 0
    }
    $state = Get-ContainerState
    if ($state -eq 'running') { Wait-LocalPostgres; return }
    if ($state) { Invoke-Native 'docker start' { docker start $Container | Out-Null }; Wait-LocalPostgres; return }

    New-Item -ItemType Directory -Force $LocalRoot | Out-Null
    if (-not (Test-Path $PasswordFile)) {
        $pw = -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 32 | ForEach-Object { [char]$_ })
        [System.IO.File]::WriteAllText($PasswordFile, $pw)
    }
    $appPw = Get-DbPassword
    $superPw = -join ((48..57) + (65..90) + (97..122) | Get-Random -Count 32 | ForEach-Object { [char]$_ })
    Write-Host "Creating $Container from $Image on 127.0.0.1:$DbPort"
    Invoke-Native 'docker run' {
        docker run -d --name $Container -p "127.0.0.1:${DbPort}:5432" -v "${Volume}:/var/lib/postgresql/data" `
            -e "POSTGRES_PASSWORD=$superPw" -e "APP_DB_USER=$DbUser" -e "APP_DB_PASSWORD=$appPw" -e "APP_DB_NAME=$DbName" `
            $Image | Out-Null
    }
    Wait-LocalPostgres
}

function Invoke-LocalSql([string]$Sql, [string]$User = 'postgres', [string]$Database = 'postgres') {
    Invoke-Native 'psql' { docker exec $Container psql -v ON_ERROR_STOP=1 -q -U $User -d $Database -c $Sql | Out-Null }
}

function Invoke-Refresh {
    $prod = Get-ProdPostgres
    $prodImage = (& docker inspect --format '{{.Config.Image}}' $prod)
    $prodApp = (& docker ps -q --filter 'label=com.docker.compose.project=hrflow-prod' --filter 'label=com.docker.compose.service=app' | Select-Object -First 1)
    $prodVersion = if ($prodApp) { (& docker inspect --format '{{.Config.Image}}' $prodApp) } else { 'unknown' }

    New-Item -ItemType Directory -Force $LocalRoot | Out-Null
    $dumpName = "hrflow-localcopy-$([guid]::NewGuid().ToString('N')).dump"
    $localDump = Join-Path $LocalRoot 'prod.dump'
    try {
        Write-Host '1/5 Dumping the production database (read only)'
        try {
            Invoke-Native 'pg_dump' { docker exec $prod sh -c "PGPASSWORD=`"`$APP_DB_PASSWORD`" pg_dump -U `"`$APP_DB_USER`" -d `"`$APP_DB_NAME`" -Fc -f /tmp/$dumpName" }
            Invoke-Native 'docker cp (from production)' { docker cp "${prod}:/tmp/$dumpName" $localDump }
        } finally {
            & docker exec $prod rm -f "/tmp/$dumpName" *> $null
        }

        Write-Host '2/5 Restoring into a fresh local database'
        Start-LocalPostgres $prodImage
        Invoke-LocalSql "DROP DATABASE IF EXISTS $DbName WITH (FORCE)"
        Invoke-LocalSql "CREATE DATABASE $DbName OWNER $DbUser"
        Invoke-LocalSql "REVOKE ALL ON DATABASE $DbName FROM PUBLIC"
        Invoke-Native 'docker cp (to local)' { docker cp $localDump "${Container}:/tmp/db.dump" }
        try {
            Invoke-Native 'pg_restore' { docker exec $Container pg_restore -U $DbUser -d $DbName --no-owner --no-acl --exit-on-error /tmp/db.dump }
        } finally {
            & docker exec $Container rm -f /tmp/db.dump *> $null
        }
    } finally {
        Remove-Item $localDump -Force -ErrorAction SilentlyContinue
    }

    Write-Host '3/5 Revoking copied sign-in sessions'
    Invoke-LocalSql 'UPDATE auth_sessions SET revoked_at = now(), refresh_token_enc = NULL WHERE revoked_at IS NULL' $DbUser $DbName

    Write-Host '4/5 Applying this checkout''s migrations (alembic upgrade head)'
    $saved = $env:DATABASE_URL
    try {
        $env:DATABASE_URL = Get-DatabaseUrl
        Push-Location $BeDir
        try { Invoke-Native 'alembic upgrade head' { & (Get-Python) -m alembic upgrade head } } finally { Pop-Location }
    } finally {
        $env:DATABASE_URL = $saved
    }

    if ($SkipFiles) {
        Write-Host '5/5 Skipped the documents copy (-SkipFiles)'
    } else {
        Write-Host "5/5 Mirroring production documents into $LocalDocuments"
        if (-not (Test-Path $ProdDocuments)) { throw "Production documents folder not found: $ProdDocuments" }
        & robocopy $ProdDocuments $LocalDocuments /MIR /R:1 /W:1 /NFL /NDL /NP /NJH /NJS | Out-Null
        if ($LASTEXITCODE -ge 8) { throw "robocopy failed (exit $LASTEXITCODE)" }
        $global:LASTEXITCODE = 0
    }

    $branch = (& git -C $RepoRoot rev-parse --abbrev-ref HEAD)
    $commit = (& git -C $RepoRoot rev-parse --short HEAD)
    [System.IO.File]::WriteAllText($InfoFile, "Copied $(Get-Date -Format 'yyyy-MM-dd HH:mm') from production $prodVersion; migrated with $branch@$commit`n")
    Write-Host "Done. Start the backend with: .\deploy\local\prod-copy.ps1 run"
}

function Invoke-Run {
    if ((Get-ContainerState) -ne 'running') {
        if (-not (Get-ContainerState)) { throw "No local copy yet. Run: .\deploy\local\prod-copy.ps1 refresh" }
        Invoke-Native 'docker start' { docker start $Container | Out-Null }
        Wait-LocalPostgres
    }
    if (Test-Path $InfoFile) { Write-Host (Get-Content $InfoFile -Raw).Trim() }

    # Overrides for this process only (real environment variables win over .env in be/config.py).
    $overrides = @{
        DB_TYPE              = 'postgres'
        DATABASE_URL         = (Get-DatabaseUrl)
        FILE_STORAGE_BACKEND = 'local'
        HRFLOW_FILES_ROOT    = $LocalDocuments
        SESSION_COOKIE_NAME  = 'hrflow_prodcopy_session'
    }
    $saved = @{}
    foreach ($k in $overrides.Keys) { $saved[$k] = [Environment]::GetEnvironmentVariable($k); [Environment]::SetEnvironmentVariable($k, $overrides[$k]) }
    $reload = if ($NoReload) { 'False' } else { 'True' }
    # PowerShell cannot set an empty variable, so Python blanks these: no Google Sheets export, no Drive folder.
    $py = "import os, uvicorn; os.environ['SPREADSHEET_ID'] = ''; os.environ['DRIVE_ROOT_FOLDER_ID'] = ''; " +
          "uvicorn.run('main:app', host='127.0.0.1', port=$ApiPort, reload=$reload)"
    Write-Host "Backend on http://127.0.0.1:$ApiPort using the production copy (Ctrl+C to stop)"
    Push-Location $BeDir
    try { & (Get-Python) -c $py } finally {
        Pop-Location
        foreach ($k in $saved.Keys) { [Environment]::SetEnvironmentVariable($k, $saved[$k]) }
    }
}

function Invoke-MigrateFiles {
    if ((Get-ContainerState) -ne 'running') {
        if (-not (Get-ContainerState)) { throw "No local copy yet. Run: .\deploy\local\prod-copy.ps1 refresh" }
        Invoke-Native 'docker start' { docker start $Container | Out-Null }
        Wait-LocalPostgres
    }
    $overrides = @{
        DB_TYPE              = 'postgres'
        DATABASE_URL         = (Get-DatabaseUrl)
        FILE_STORAGE_BACKEND = 'local'
        HRFLOW_FILES_ROOT    = $LocalDocuments
    }
    $saved = @{}
    foreach ($k in $overrides.Keys) { $saved[$k] = [Environment]::GetEnvironmentVariable($k); [Environment]::SetEnvironmentVariable($k, $overrides[$k]) }
    $argv = @((Join-Path $RepoRoot 'scripts\migrate_file_layout.py'), '-v')
    if ($Apply) { $argv += '--apply' }
    if ($Only) { $argv += @('--only', $Only) }
    Write-Host "File migration on the COPY ($(if ($Apply) { 'APPLY' } else { 'dry run' })): $LocalDocuments"
    try { & (Get-Python) @argv; if ($LASTEXITCODE) { throw "migrate_file_layout.py failed (exit $LASTEXITCODE)" } } finally {
        foreach ($k in $saved.Keys) { [Environment]::SetEnvironmentVariable($k, $saved[$k]) }
    }
}

function Invoke-Status {
    $state = Get-ContainerState
    Write-Host "Container ${Container}: $(if ($state) { $state } else { 'not created' })"
    if (Test-Path $InfoFile) { Write-Host (Get-Content $InfoFile -Raw).Trim() }
    Write-Host "Files copy: $(if (Test-Path $LocalDocuments) { $LocalDocuments } else { 'none' })"
}

function Invoke-Reset {
    if (Get-ContainerState) { Invoke-Native 'docker rm' { docker rm -f $Container | Out-Null } }
    & docker volume rm $Volume *> $null
    Remove-Item $PasswordFile, $InfoFile -Force -ErrorAction SilentlyContinue
    if ($IncludeFiles -and (Test-Path $LocalDocuments)) { Remove-Item $LocalDocuments -Recurse -Force }
    Write-Host "Removed the local database copy$(if ($IncludeFiles) { ' and the files copy' })."
}

switch ($Command) {
    'refresh' { Invoke-Refresh }
    'run'     { Invoke-Run }
    'migrate-files' { Invoke-MigrateFiles }
    'status'  { Invoke-Status }
    'reset'   { Invoke-Reset }
}
