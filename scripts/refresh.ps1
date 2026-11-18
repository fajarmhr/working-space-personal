# Shared by setup and daily startup. Content hashes also work for downloaded ZIPs.
function Get-RuangFingerprint {
    param([string[]]$Paths)
    $lines = foreach ($relative in ($Paths | Sort-Object -Unique)) {
        $path = Join-Path $script:RuangRoot $relative
        if (Test-Path -LiteralPath $path -PathType Leaf) {
            "$relative=$((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash)"
        } else { "$relative=missing" }
    }
    $algorithm = [Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($algorithm.ComputeHash([Text.Encoding]::UTF8.GetBytes(($lines -join "`n")))).Replace('-', '') }
    finally { $algorithm.Dispose() }
}

function Get-RuangFrontendInputs {
    $paths = @('frontend/package.json', 'frontend/pnpm-lock.yaml', 'frontend/index.html', 'frontend/vite.config.ts', 'frontend/tsconfig.json', '.npmrc', '.node-version')
    $paths += @(Get-ChildItem -LiteralPath (Join-Path $script:RuangRoot 'frontend') -File | Where-Object { $_.Name -notlike '*.tsbuildinfo' } | ForEach-Object { 'frontend/' + $_.Name })
    foreach ($directory in @('frontend/src', 'frontend/public')) {
        $absolute = Join-Path $script:RuangRoot $directory
        if (Test-Path -LiteralPath $absolute) {
            $paths += @(Get-ChildItem -LiteralPath $absolute -Recurse -File | ForEach-Object { $_.FullName.Substring($script:RuangRoot.Length + 1).Replace('\', '/') })
        }
    }
    return Get-RuangFingerprint -Paths $paths
}

function Get-RuangFrontendOutputs {
    $directory = Join-Path $script:RuangRoot 'frontend/dist'
    if (-not (Test-Path -LiteralPath (Join-Path $directory 'index.html'))) { return '' }
    $files = @(Get-ChildItem -LiteralPath $directory -Recurse -File)
    if (-not ($files | Where-Object { $_.FullName -like '*\assets\*' })) { return '' }
    return Get-RuangFingerprint -Paths @($files | ForEach-Object { $_.FullName.Substring($script:RuangRoot.Length + 1).Replace('\', '/') })
}

function Read-RuangPreparedState {
    $state = @{}
    $path = Join-Path $script:RuangRoot '.runtime/prepared.json'
    if (Test-Path -LiteralPath $path) {
        try {
            $stored = Get-Content -LiteralPath $path -Raw | ConvertFrom-Json
            if ($stored.version -eq 1) {
                foreach ($property in $stored.PSObject.Properties) { $state[$property.Name] = $property.Value }
            }
        } catch { Write-Host 'Catatan build perlu diperbarui; memeriksa ulang instalasi.' }
    }
    return $state
}

function Save-RuangPreparedState {
    param([hashtable]$State)
    $directory = Join-Path $script:RuangRoot '.runtime'
    New-Item -ItemType Directory -Path $directory -Force | Out-Null
    $State.version = 1
    $temporary = Join-Path $directory ('prepared-' + [guid]::NewGuid().ToString('N') + '.tmp')
    try {
        $State | ConvertTo-Json | Set-Content -LiteralPath $temporary -Encoding UTF8
        Move-Item -LiteralPath $temporary -Destination (Join-Path $directory 'prepared.json') -Force
    } finally { if (Test-Path -LiteralPath $temporary) { Remove-Item -LiteralPath $temporary } }
}

function Update-RuangInstallation {
    param([switch]$SkipBuild)
    $node = Get-RuangNode
    $pnpm = Get-RuangPnpm
    $state = Read-RuangPreparedState
    $frontendDependencies = Get-RuangFingerprint -Paths @('frontend/package.json', 'frontend/pnpm-lock.yaml', 'frontend/pnpm-workspace.yaml', 'frontend/.npmrc', '.npmrc', '.node-version')
    $backendDependencies = Get-RuangFingerprint -Paths @('backend/pyproject.toml', 'backend/uv.lock', '.python-version')
    $ocr = Get-RuangFingerprint -Paths @('scripts/ocr-models.json', 'scripts/setup-ocr.ps1')

    if ($state.backendDependencies -ne $backendDependencies -or -not (Test-Path -LiteralPath (Join-Path $script:RuangRoot 'backend/.venv/Scripts/python.exe'))) {
        if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
            throw 'Pembaruan dependensi Python memerlukan uv. Pasang uv lalu jalankan start.cmd lagi.'
        }
        Write-Host 'Memperbarui dependensi backend dari lockfile...'
        Invoke-RuangNative -Executable 'uv' -Arguments @('sync', '--project', 'backend', '--frozen')
        $state.backendDependencies = $backendDependencies
        Save-RuangPreparedState $state
    }
    if ($state.frontendDependencies -ne $frontendDependencies -or -not (Test-Path -LiteralPath (Join-Path $script:RuangRoot 'frontend/node_modules/.modules.yaml'))) {
        Write-Host 'Memperbarui dependensi frontend dari lockfile...'
        Invoke-RuangNative -Executable $node -Arguments @($pnpm, '--dir', 'frontend', 'install', '--frozen-lockfile', '--ignore-scripts')
        $state.frontendDependencies = $frontendDependencies
        # A reinstalled dependency tree invalidates an existing build too.
        $state.frontendBuild = ''
        Save-RuangPreparedState $state
    }
    $manifest = Get-Content -LiteralPath (Join-Path $script:RuangRoot 'scripts/ocr-models.json') -Raw | ConvertFrom-Json
    $missingOcr = @($manifest.models | Where-Object { -not (Test-Path -LiteralPath (Join-Path $script:RuangRoot ('.runtime/ocr/tessdata/' + $_.file))) }).Count -gt 0
    if ($state.ocr -ne $ocr -or $missingOcr) {
        & (Join-Path $script:RuangRoot 'scripts/setup-ocr.ps1')
        $state.ocr = $ocr
        Save-RuangPreparedState $state
    }
    if (-not $SkipBuild) {
        $inputs = Get-RuangFrontendInputs
        $outputs = Get-RuangFrontendOutputs
        if ($state.frontendBuild -ne $inputs -or -not $outputs -or $state.frontendOutputs -ne $outputs) {
            Write-Host 'Membangun frontend terbaru...'
            Invoke-RuangNative -Executable $node -Arguments @($pnpm, '--dir', 'frontend', 'build')
            $outputs = Get-RuangFrontendOutputs
            if (-not $outputs) { throw 'Build frontend tidak menghasilkan index dan assets. Server tidak dijalankan.' }
            if ((Get-RuangFrontendInputs) -ne $inputs) { throw 'Source berubah saat build. Jalankan start.cmd lagi setelah pembaruan selesai.' }
            $state.frontendBuild = $inputs
            $state.frontendOutputs = $outputs
            Save-RuangPreparedState $state
        }
    }
}
