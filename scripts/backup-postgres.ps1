param(
    [int]$DailyRetention = 14,
    [int]$WeeklyRetention = 8,
    [int]$MonthlyRetention = 12
)

$ErrorActionPreference = 'Stop'
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
New-Item -ItemType Directory -Force -Path (Join-Path $root 'backups') | Out-Null
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$dailyDir = Join-Path $root "backups/daily/$stamp"
New-Item -ItemType Directory -Force -Path $dailyDir | Out-Null

$containerDump = "/tmp/adsenze-$stamp.dump"
docker compose exec -T db pg_dump -Fc -Z 9 -U "$env:POSTGRES_USER" "$env:POSTGRES_DB" -f $containerDump
if ($LASTEXITCODE -ne 0) { throw 'PostgreSQL pg_dump failed.' }
$hostDump = Join-Path $dailyDir "database.dump"
docker compose cp "db:$containerDump" $hostDump
docker compose exec -T db rm -f $containerDump
Get-FileHash $hostDump -Algorithm SHA256 | Select-Object Hash,Path | Format-Table -HideTableHeaders | Out-File (Join-Path $dailyDir 'database.sha256')

$mediaArchive = Join-Path $dailyDir 'media.tar.gz'
docker compose exec -T backend sh -c 'tar czf /tmp/adsenze-media.tar.gz -C /app/private-media .'
if ($LASTEXITCODE -ne 0) { throw 'Media archive failed.' }
docker compose cp "backend:/tmp/adsenze-media.tar.gz" $mediaArchive
docker compose exec -T backend rm -f /tmp/adsenze-media.tar.gz
Get-FileHash $mediaArchive -Algorithm SHA256 | Select-Object Hash,Path | Format-Table -HideTableHeaders | Out-File (Join-Path $dailyDir 'media.sha256')

Get-ChildItem (Join-Path $root 'backups/daily') -Directory |
    Sort-Object Name -Descending |
    Select-Object -Skip $DailyRetention |
    Remove-Item -Recurse -Force

Write-Output "Backup created in $dailyDir"
