$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
. (Join-Path $projectRoot 'scripts/refresh.ps1')
$fixture = Join-Path $projectRoot ('.cache/startup-test-' + [guid]::NewGuid().ToString('N'))
$script:RuangRoot = $fixture
$global:RuangRefreshCalls = @()
$script:FailBuild = $false
function Assert($condition, [string]$message) { if (-not $condition) { throw $message } }
function Write-Fixture([string]$relative, [string]$content) {
    $path = Join-Path $fixture $relative
    New-Item -ItemType Directory -Path (Split-Path -Parent $path) -Force | Out-Null
    [IO.File]::WriteAllText($path, $content)
}
function Get-RuangNode { return 'fixture-node' }
function Get-RuangPnpm { return 'fixture-pnpm' }
function Get-RuangUv { return 'fixture-uv' }
function Invoke-RuangNative {
    param([string]$Executable, [string[]]$Arguments)
    if ($Executable -eq 'fixture-uv') {
        $global:RuangRefreshCalls += 'backend'
        Assert (($Arguments -join ' ') -eq 'sync --project backend --locked') 'Backend must validate its lockfile.'
        Write-Fixture 'backend/.venv/Scripts/python.exe' 'fixture'
    } elseif ($Arguments -contains 'install') {
        $global:RuangRefreshCalls += 'install'
        Assert ($Arguments -contains '--frozen-lockfile') 'Frontend must use frozen lockfile.'
        Write-Fixture 'frontend/node_modules/.modules.yaml' 'fixture'
    } elseif ($Arguments -contains 'build') {
        $global:RuangRefreshCalls += 'build'
        if ($script:FailBuild) { throw 'Synthetic build failure' }
        Write-Fixture 'frontend/dist/index.html' '<script src="assets/app.js"></script>'
        Write-Fixture 'frontend/dist/assets/app.js' (Get-RuangFrontendInputs)
    } else { throw 'Unexpected native invocation.' }
}

try {
    foreach ($file in @('frontend/package.json', 'frontend/pnpm-lock.yaml', 'frontend/index.html', 'frontend/vite.config.ts', 'frontend/tsconfig.json', 'frontend/src/main.ts', 'frontend/public/icon.svg', 'backend/pyproject.toml', 'backend/uv.lock', '.npmrc', '.node-version', '.python-version')) { Write-Fixture $file 'initial' }
    Write-Fixture 'scripts/ocr-models.json' '{"models":[{"file":"eng.traineddata"}]}'
    Write-Fixture 'scripts/setup-ocr.ps1' '$global:RuangRefreshCalls += "ocr"; New-Item -ItemType Directory -Path (Join-Path (Split-Path -Parent $PSScriptRoot) ".runtime/ocr/tessdata") -Force | Out-Null; Set-Content -LiteralPath (Join-Path (Split-Path -Parent $PSScriptRoot) ".runtime/ocr/tessdata/eng.traineddata") -Value "fixture"'

    Update-RuangInstallation
    Assert (($global:RuangRefreshCalls -join ',') -eq 'backend,install,ocr,build') 'First preparation must synchronize and build.'
    $global:RuangRefreshCalls = @()
    Update-RuangInstallation
    Assert ($global:RuangRefreshCalls.Count -eq 0) 'Unchanged startup must be offline with no installs/build.'

    $timestamp = (Get-Item (Join-Path $fixture 'frontend/src/main.ts')).LastWriteTime
    Write-Fixture 'frontend/src/main.ts' 'changed source'
    (Get-Item (Join-Path $fixture 'frontend/src/main.ts')).LastWriteTime = $timestamp
    Update-RuangInstallation
    Assert (($global:RuangRefreshCalls -join ',') -eq 'build') 'Source change with unchanged timestamp must rebuild only.'
    $global:RuangRefreshCalls = @()
    Write-Fixture 'frontend/src/new.ts' 'new source'
    Update-RuangInstallation
    Remove-Item -LiteralPath (Join-Path $fixture 'frontend/src/new.ts')
    Update-RuangInstallation
    Assert (($global:RuangRefreshCalls -join ',') -eq 'build,build') 'Added and deleted source files must rebuild.'

    $global:RuangRefreshCalls = @()
    Write-Fixture 'frontend/pnpm-lock.yaml' 'updated lock'
    Update-RuangInstallation
    Assert (($global:RuangRefreshCalls -join ',') -eq 'install,build') 'Frontend lock update must install and rebuild.'
    $global:RuangRefreshCalls = @()
    Write-Fixture 'frontend/pnpm-workspace.yaml' 'overrides: security-patch'
    Update-RuangInstallation
    Assert (($global:RuangRefreshCalls -join ',') -eq 'install,build') 'Workspace override update must install and rebuild.'
    $global:RuangRefreshCalls = @()
    Update-RuangInstallation
    Assert ($global:RuangRefreshCalls.Count -eq 0) 'Unchanged overrides must not trigger install or build.'
    $global:RuangRefreshCalls = @()
    Write-Fixture 'backend/uv.lock' 'updated backend lock'
    Update-RuangInstallation
    Assert (($global:RuangRefreshCalls -join ',') -eq 'backend') 'Backend lock update should not rebuild frontend.'

    $global:RuangRefreshCalls = @()
    Remove-Item -LiteralPath (Join-Path $fixture 'frontend/dist/assets/app.js')
    Update-RuangInstallation
    Write-Fixture 'frontend/dist/assets/app.js' 'tampered output'
    Update-RuangInstallation
    Assert (($global:RuangRefreshCalls -join ',') -eq 'build,build') 'Missing and corrupted build outputs must rebuild.'

    $global:RuangRefreshCalls = @()
    Write-Fixture 'frontend/src/main.ts' 'build failure source'
    $before = (Read-RuangPreparedState).frontendBuild
    $script:FailBuild = $true
    $failed = $false
    try { Update-RuangInstallation } catch { $failed = $_.Exception.Message -eq 'Synthetic build failure' }
    Assert $failed 'Build failure must stop startup.'
    Assert ((Read-RuangPreparedState).frontendBuild -eq $before) 'Failed build must not be marked ready.'
    $script:FailBuild = $false
    Update-RuangInstallation
    Assert ((Read-RuangPreparedState).frontendBuild -eq (Get-RuangFrontendInputs)) 'Retry must prepare failed source.'

    $global:RuangRefreshCalls = @()
    Write-Fixture 'frontend/src/main.ts' 'skip build source'
    Update-RuangInstallation -SkipBuild
    Assert ($global:RuangRefreshCalls.Count -eq 0) 'SkipBuild should defer source build.'
    Update-RuangInstallation
    Assert (($global:RuangRefreshCalls -join ',') -eq 'build') 'Daily start must finish deferred setup build.'
    $global:RuangRefreshCalls = @()
    Remove-Item -LiteralPath (Join-Path $fixture '.runtime/ocr/tessdata/eng.traineddata')
    Update-RuangInstallation
    Assert (($global:RuangRefreshCalls -join ',') -eq 'ocr') 'Missing OCR model must be repaired.'

    # Exercise the real startup entrypoint: port conflict must precede refresh/migration.
    Copy-Item -LiteralPath (Join-Path $projectRoot 'scripts/start.ps1') -Destination (Join-Path $fixture 'scripts/start.ps1')
    Copy-Item -LiteralPath (Join-Path $projectRoot 'scripts/refresh.ps1') -Destination (Join-Path $fixture 'scripts/refresh.ps1')
    Write-Fixture 'scripts/common.ps1' '$ErrorActionPreference = "Stop"; $script:RuangRoot = Split-Path -Parent $PSScriptRoot'
    $listener = New-Object System.Net.Sockets.TcpListener([Net.IPAddress]::Loopback, 0)
    try {
        $listener.Start()
        $port = $listener.LocalEndpoint.Port
        $stateBefore = [IO.File]::ReadAllText((Join-Path $fixture '.runtime/prepared.json'))
        $ErrorActionPreference = 'Continue'
        $output = & powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $fixture 'scripts/start.ps1') -NoBrowser -Port $port 2>&1
        $ErrorActionPreference = 'Stop'
        Assert ($LASTEXITCODE -ne 0) 'Busy port must reject startup.'
        Assert (($output | Out-String) -match 'sedang dipakai') 'Startup must detect busy port before needing dependencies.'
        Assert ([IO.File]::ReadAllText((Join-Path $fixture '.runtime/prepared.json')) -eq $stateBefore) 'Busy port must not modify prepared state.'
    } finally { $listener.Stop() }
    Write-Host 'PASS: startup refresh source/lock/output detection, offline no-op, failed-build retry, SkipBuild, OCR repair, and busy-port ordering.'
} finally {
    # Keep isolated fixtures under .cache for inspection; never touch user data.
}
