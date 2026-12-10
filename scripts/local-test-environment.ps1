param(
    [ValidateSet('Prepare', 'Start', 'Stop', 'Reset', 'Destroy', 'ShowCredentials', 'Verify')]
    [string]$Action = 'Prepare'
)

$ErrorActionPreference = 'Stop'
$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
$BackendRoot = Join-Path $ProjectRoot 'backend'
$FrontendRoot = Join-Path $ProjectRoot 'frontend'
$DataRoot = Join-Path $env:LOCALAPPDATA 'Adsenze-Isolated-PTC'
$MarkerPath = Join-Path $DataRoot '.adsenze-test-environment'
$DatabasePath = Join-Path $DataRoot 'test.sqlite3'
$RuntimePath = Join-Path $DataRoot 'runtime.json'
$CredentialsPath = Join-Path $DataRoot 'credentials.txt'
$BackendPidPath = Join-Path $DataRoot 'backend.pid'
$FrontendPidPath = Join-Path $DataRoot 'frontend.pid'
$BackendPort = 8001
$FrontendPort = 5174

function Set-PrivateAcl {
    param([Parameter(Mandatory = $true)][string]$Path, [switch]$Directory)
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    if ($Directory) {
        $acl = New-Object Security.AccessControl.DirectorySecurity
        $acl.SetAccessRuleProtection($true, $false)
        $acl.SetOwner($identity.User)
        $inheritance = [Security.AccessControl.InheritanceFlags]'ContainerInherit, ObjectInherit'
        $rule = [Security.AccessControl.FileSystemAccessRule]::new(
            $identity.User,
            [Security.AccessControl.FileSystemRights]::FullControl,
            $inheritance,
            [Security.AccessControl.PropagationFlags]::None,
            [Security.AccessControl.AccessControlType]::Allow
        )
    } else {
        $acl = New-Object Security.AccessControl.FileSecurity
        $acl.SetAccessRuleProtection($true, $false)
        $acl.SetOwner($identity.User)
        $rule = [Security.AccessControl.FileSystemAccessRule]::new(
            $identity.User,
            [Security.AccessControl.FileSystemRights]::FullControl,
            [Security.AccessControl.AccessControlType]::Allow
        )
    }
    $acl.AddAccessRule($rule)
    Set-Acl -LiteralPath $Path -AclObject $acl
}

function Assert-TestRoot {
    if (-not (Test-Path -LiteralPath $DataRoot -PathType Container)) {
        throw "The isolated test environment does not exist at $DataRoot. Run Prepare first."
    }
    if (-not (Test-Path -LiteralPath $MarkerPath -PathType Leaf)) {
        throw 'Refusing to use or remove a directory without the Adsenze test-environment marker.'
    }
    $resolvedRoot = (Resolve-Path -LiteralPath $DataRoot).Path.TrimEnd('\')
    $resolvedLocalAppData = (Resolve-Path -LiteralPath $env:LOCALAPPDATA).Path.TrimEnd('\')
    if (-not $resolvedRoot.StartsWith($resolvedLocalAppData + '\', [StringComparison]::OrdinalIgnoreCase)) {
        throw 'The test data directory is outside the current user LocalAppData directory.'
    }
    if ((Get-Content -LiteralPath $MarkerPath -Raw).Trim() -ne 'ADSenze isolated disposable test environment v1') {
        throw 'The test-environment marker is invalid.'
    }
}

function Get-Runtime {
    Assert-TestRoot
    if (-not (Test-Path -LiteralPath $RuntimePath -PathType Leaf)) {
        throw 'The local runtime configuration is missing. Run Prepare first.'
    }
    return Get-Content -LiteralPath $RuntimePath -Raw | ConvertFrom-Json
}

function Set-TestEnvironment {
    param([Parameter(Mandatory = $true)]$Runtime)
    $env:DJANGO_SETTINGS_MODULE = 'config.settings.development'
    $env:DJANGO_DEBUG = '1'
    $env:DJANGO_SECRET_KEY = $Runtime.django_secret_key
    $env:DJANGO_ALLOWED_HOSTS = 'localhost,127.0.0.1'
    $env:TOTP_ENCRYPTION_KEY = ''
    $env:DATA_ENCRYPTION_KEY = ''
    $env:DATABASE_URL = $Runtime.database_url
    $env:REDIS_URL = ''
    $env:SANDBOX_ONLY = '1'
    $env:CRYPTO_DEPOSIT_WALLETS = '{}'
    $env:EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
    $env:EMAIL_HOST = ''
    $env:EMAIL_HOST_USER = ''
    $env:EMAIL_HOST_PASSWORD = ''
    $env:EMAIL_USE_TLS = '0'
    $env:EMAIL_USE_SSL = '0'
    $env:FRONTEND_BASE_URL = "http://127.0.0.1:$FrontendPort"
    $env:CORS_ALLOWED_ORIGINS = "http://localhost:$FrontendPort,http://127.0.0.1:$FrontendPort"
    $env:CSRF_TRUSTED_ORIGINS = "http://localhost:$FrontendPort,http://127.0.0.1:$FrontendPort"
    $env:MEDIA_ROOT = Join-Path $DataRoot 'media'
    $env:VITE_API_BASE_URL = "http://127.0.0.1:$BackendPort"
    $env:ADSENZE_TEST_CREDENTIALS = $Runtime.credentials_path
    $env:ADSENZE_TEST_DATABASE = $Runtime.database_path
}

function Invoke-BackendManagementCommand {
    param([Parameter(Mandatory = $true)][string[]]$Arguments)
    Push-Location $BackendRoot
    try {
        & python @Arguments
        if ($LASTEXITCODE -ne 0) {
            throw "Backend command failed with exit code $LASTEXITCODE."
        }
    } finally {
        Pop-Location
    }
}

function Get-SecretString {
    $bytes = New-Object byte[] 36
    $generator = [Security.Cryptography.RandomNumberGenerator]::Create()
    try {
        $generator.GetBytes($bytes)
    } finally {
        $generator.Dispose()
    }
    return [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+', 'A').Replace('/', 'B') + 'Z9!'
}

function New-TestEnvironment {
    if (Test-Path -LiteralPath $DataRoot) {
        throw "Refusing to overwrite an existing path: $DataRoot. Use Reset only for a marked test environment."
    }
    New-Item -ItemType Directory -Path $DataRoot | Out-Null
    Set-PrivateAcl -Path $DataRoot -Directory
    Set-Content -LiteralPath $MarkerPath -Value 'ADSenze isolated disposable test environment v1' -Encoding ASCII
    Set-PrivateAcl -Path $MarkerPath

    $ordinaryPassword = Get-SecretString
    $adminPassword = Get-SecretString
    $secretKey = Get-SecretString
    $credentials = @(
        'Adsenze local isolated test accounts',
        'User: ptc.user@example.test',
        "Password: $ordinaryPassword",
        '',
        'Staff operator: ptc.admin@example.test',
        "Password: $adminPassword",
        '',
        'These credentials are for the isolated local test database only.'
    ) -join "`r`n"
    Set-Content -LiteralPath $CredentialsPath -Value $credentials -Encoding UTF8
    Set-PrivateAcl -Path $CredentialsPath

    $databaseUrl = 'sqlite:///' + $DatabasePath.Replace('\', '/')
    $runtime = [ordered]@{
        database_path = $DatabasePath
        database_url = $databaseUrl
        django_secret_key = $secretKey
        credentials_path = $CredentialsPath
        backend_port = $BackendPort
        frontend_port = $FrontendPort
    }
    $runtime | ConvertTo-Json | Set-Content -LiteralPath $RuntimePath -Encoding UTF8
    Set-PrivateAcl -Path $RuntimePath
    Set-TestEnvironment -Runtime $runtime

    Push-Location $ProjectRoot
    try {
        $primaryUrlLine = Get-Content -LiteralPath (Join-Path $ProjectRoot '.env') -ErrorAction SilentlyContinue |
            Where-Object { $_ -match '^\s*DATABASE_URL\s*=' } |
            Select-Object -First 1
        if ($primaryUrlLine) {
            $primaryUrl = ($primaryUrlLine -split '=', 2)[1].Trim().Trim('"').Trim("'")
            if ($primaryUrl -eq $databaseUrl) {
                throw 'The isolated database URL matches the primary .env database URL; refusing to continue.'
            }
        }
        Invoke-BackendManagementCommand -Arguments @('manage.py', 'migrate', '--noinput')
        Invoke-BackendManagementCommand -Arguments @('tools\seed_local_test_environment.py')
        Invoke-BackendManagementCommand -Arguments @('manage.py', 'check')
    } catch {
        throw "Isolated database preparation failed. No primary database changes were made. Details: $($_.Exception.Message)"
    } finally {
        Pop-Location
    }
    Write-Output 'Isolated database created and seeded successfully.'
    Write-Output "Private test credentials: $CredentialsPath"
    Write-Output 'Passwords were not printed to this terminal.'
    Write-Output 'Run this script with -Action Start to launch the isolated frontend and backend.'
}

function Stop-TestServices {
    Assert-TestRoot
    $targets = @(
        @{ Path = $BackendPidPath; Expected = 'manage.py runserver 127.0.0.1:8001' },
        @{ Path = $FrontendPidPath; Expected = 'vite.js --host 127.0.0.1 --port 5174' }
    )
    foreach ($target in $targets) {
        if (-not (Test-Path -LiteralPath $target.Path -PathType Leaf)) {
            continue
        }
        $pidValue = (Get-Content -LiteralPath $target.Path -Raw).Trim()
        $processId = 0
        if (-not [int]::TryParse($pidValue, [ref]$processId)) {
            throw "Invalid process id file: $($target.Path)"
        }
        $process = Get-CimInstance Win32_Process -Filter "ProcessId=$processId" -ErrorAction SilentlyContinue
        if ($process) {
            if ($process.CommandLine -notlike "*$($target.Expected)*") {
                throw "Refusing to stop PID $processId because it is not the expected isolated test service."
            }
            Stop-Process -Id $processId
        }
        Remove-Item -LiteralPath $target.Path -Force
    }
    Write-Output 'Isolated test services stopped.'
}

function Start-TestServices {
    $runtime = Get-Runtime
    Set-TestEnvironment -Runtime $runtime
    $pythonPath = (Get-Command python.exe).Source
    $nodePath = (Get-Command node.exe).Source
    $vitePath = Join-Path $FrontendRoot 'node_modules\vite\bin\vite.js'
    if (-not (Test-Path -LiteralPath $vitePath -PathType Leaf)) {
        throw 'Vite dependencies are not installed. Run npm --prefix frontend ci first.'
    }
    if ((Test-Path -LiteralPath $BackendPidPath -PathType Leaf) -or (Test-Path -LiteralPath $FrontendPidPath -PathType Leaf)) {
        throw 'PID files already exist. Run Stop first, then Start.'
    }
    $backend = Start-Process -FilePath $pythonPath `
        -ArgumentList @('manage.py', 'runserver', "127.0.0.1:$BackendPort", '--noreload') `
        -WorkingDirectory $BackendRoot `
        -RedirectStandardOutput (Join-Path $DataRoot 'backend.log') `
        -RedirectStandardError (Join-Path $DataRoot 'backend-error.log') `
        -PassThru
    $backend.Id | Set-Content -LiteralPath $BackendPidPath -Encoding ASCII
    $frontend = Start-Process -FilePath $nodePath `
        -ArgumentList @($vitePath, '--host', '127.0.0.1', '--port', "$FrontendPort", '--strictPort', '--bypass-lock') `
        -WorkingDirectory $FrontendRoot `
        -RedirectStandardOutput (Join-Path $DataRoot 'frontend.log') `
        -RedirectStandardError (Join-Path $DataRoot 'frontend-error.log') `
        -PassThru
    $frontend.Id | Set-Content -LiteralPath $FrontendPidPath -Encoding ASCII

    $ready = $false
    for ($attempt = 0; $attempt -lt 30; $attempt++) {
        try {
            $health = Invoke-WebRequest -Uri "http://127.0.0.1:$BackendPort/health/" -TimeoutSec 2 -UseBasicParsing
            $front = Invoke-WebRequest -Uri "http://127.0.0.1:$FrontendPort/" -TimeoutSec 2 -UseBasicParsing
            $backendListener = Get-NetTCPConnection -State Listen -LocalPort $BackendPort -ErrorAction SilentlyContinue |
                Where-Object { $_.OwningProcess -eq $backend.Id }
            $frontendListener = Get-NetTCPConnection -State Listen -LocalPort $FrontendPort -ErrorAction SilentlyContinue |
                Where-Object { $_.OwningProcess -eq $frontend.Id }
            if ([int]$health.StatusCode -eq 200 -and [int]$front.StatusCode -eq 200 -and $backendListener -and $frontendListener) {
                $ready = $true
                break
            }
        } catch {
            Start-Sleep -Seconds 1
        }
    }
    if (-not $ready) {
        Write-Output 'Backend startup log:'
        Get-Content -LiteralPath (Join-Path $DataRoot 'backend-error.log') -ErrorAction SilentlyContinue
        Write-Output 'Frontend startup log:'
        Get-Content -LiteralPath (Join-Path $DataRoot 'frontend-error.log') -ErrorAction SilentlyContinue
        Stop-TestServices
        throw 'The isolated test services did not become ready.'
    }
    Write-Output "Isolated backend: http://127.0.0.1:$BackendPort"
    Write-Output "Isolated frontend: http://127.0.0.1:$FrontendPort"
    try {
        Test-TestEnvironment
    } catch {
        Stop-TestServices
        throw
    }
    Write-Output 'Sign in using the private credentials file opened by ShowCredentials.'
}

function Test-TestEnvironment {
    $runtime = Get-Runtime
    Set-TestEnvironment -Runtime $runtime
    Push-Location $BackendRoot
    try {
        & python 'tools\verify_local_test_environment.py'
        if ($LASTEXITCODE -ne 0) {
            throw "Local environment verification failed with exit code $LASTEXITCODE."
        }
    } finally {
        Pop-Location
    }
}

function Reset-TestEnvironment {
    Assert-TestRoot
    Stop-TestServices
    foreach ($file in @(
        $DatabasePath,
        "$DatabasePath-wal",
        "$DatabasePath-shm",
        "$DatabasePath-journal",
        $RuntimePath,
        $CredentialsPath,
        $BackendPidPath,
        $FrontendPidPath,
        (Join-Path $DataRoot 'backend.log'),
        (Join-Path $DataRoot 'backend-error.log'),
        (Join-Path $DataRoot 'frontend.log'),
        (Join-Path $DataRoot 'frontend-error.log')
    )) {
        if (Test-Path -LiteralPath $file -PathType Leaf) {
            Remove-Item -LiteralPath $file -Force
        }
    }
    $mediaPath = Join-Path $DataRoot 'media'
    if (Test-Path -LiteralPath $mediaPath -PathType Container) {
        Remove-Item -LiteralPath $mediaPath -Recurse -Force
    }
    $remainingItems = @(Get-ChildItem -LiteralPath $DataRoot -Force)
    if ($remainingItems.Count -ne 1 -or $remainingItems[0].Name -ne '.adsenze-test-environment') {
        throw 'Unexpected files remain in the test directory; refusing to remove its safety marker.'
    }
    Remove-Item -LiteralPath $MarkerPath -Force
    Remove-Item -LiteralPath $DataRoot -Force
    New-TestEnvironment
}

function Destroy-TestEnvironment {
    Assert-TestRoot
    Stop-TestServices
    $confirmation = Read-Host "Type DESTROY TEST ENVIRONMENT to delete only $DataRoot"
    if ($confirmation -cne 'DESTROY TEST ENVIRONMENT') {
        throw 'Confirmation did not match; the test environment was not deleted.'
    }
    $resolvedRoot = (Resolve-Path -LiteralPath $DataRoot).Path.TrimEnd('\')
    if ($resolvedRoot -ne (Join-Path $env:LOCALAPPDATA 'Adsenze-Isolated-PTC').TrimEnd('\')) {
        throw 'Resolved test directory changed; refusing to delete.'
    }
    Remove-Item -LiteralPath $DataRoot -Recurse -Force
    Write-Output 'The isolated test directory was destroyed. The project and primary database were not touched.'
}

switch ($Action) {
    'Prepare' { New-TestEnvironment }
    'Start' { Start-TestServices }
    'Stop' { Stop-TestServices }
    'Reset' { Reset-TestEnvironment }
    'Destroy' { Destroy-TestEnvironment }
    'Verify' { Test-TestEnvironment }
    'ShowCredentials' {
        Assert-TestRoot
        if (-not (Test-Path -LiteralPath $CredentialsPath -PathType Leaf)) {
            throw 'The credentials file is missing. Run Prepare first.'
        }
        Start-Process -FilePath notepad.exe -ArgumentList $CredentialsPath
        Write-Output 'Opened the ACL-restricted credentials file locally; its contents are not printed here.'
    }
}
