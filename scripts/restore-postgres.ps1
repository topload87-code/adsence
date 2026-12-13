param(
    [Parameter(Mandatory=$true)][string]$BackupDirectory,
    [switch]$RestoreMedia
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
if (-not (Test-Path $BackupDirectory)) { throw 'Backup directory does not exist.' }

$dump = Join-Path $BackupDirectory 'database.dump'
$expected = Join-Path $BackupDirectory 'database.sha256'
if (-not (Test-Path $dump) -or -not (Test-Path $expected)) { throw 'Database dump or checksum is missing.' }
$actualHash = (Get-FileHash $dump -Algorithm SHA256).Hash
$recordedHash = (Get-Content $expected -Raw -Split '\s+')[0]
if ($actualHash -ne $recordedHash) { throw 'Database backup checksum verification failed.' }

Write-Host 'This restore targets the currently configured Docker Compose database. Use only an isolated environment.'
$containerDump = '/tmp/adsenze-restore.dump'
docker compose cp $dump "db:$containerDump"
docker compose exec -T db pg_restore --clean --if-exists --no-owner --no-acl -U "$env:POSTGRES_USER" -d "$env:POSTGRES_DB" $containerDump
if ($LASTEXITCODE -ne 0) { throw 'Isolated PostgreSQL restore failed.' }
docker compose exec -T db rm -f $containerDump

if ($RestoreMedia) {
    $media = Join-Path $BackupDirectory 'media.tar.gz'
    if (-not (Test-Path $media)) { throw 'Media archive is missing.' }
    docker compose cp $media "backend:/tmp/adsenze-media.tar.gz"
    docker compose exec -T backend sh -c 'mkdir -p /app/private-media && tar xzf /tmp/adsenze-media.tar.gz -C /app/private-media && rm -f /tmp/adsenze-media.tar.gz'
}

Write-Output 'Isolated restore completed. Run migrations and application health checks before any use.'
