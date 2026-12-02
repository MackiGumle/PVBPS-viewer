# Builds the end-user release:  ..\dist\SnowGlobe-<version>\{SnowGlobe.exe, mft-tree.exe, README.txt}
# and the same as a .zip next to it.
#
#   .\build.ps1            PyInstaller one-file build (default)
#   .\build.ps1 -Nuitka    Nuitka one-file build (fallback if antivirus flags the PyInstaller one)
#
# Needs: Rust (cargo), and .venv from .\setup.ps1. Build tools go into .venv only.

param([switch]$Nuitka)

$ErrorActionPreference = 'Stop'
$viewer = $PSScriptRoot
$mft = (Resolve-Path (Join-Path $viewer '..\MFT')).Path
$py = Join-Path $viewer '.venv\Scripts\python.exe'
$work = Join-Path $viewer 'build'

function Invoke-Step([string]$what, [scriptblock]$cmd) {
    Write-Host "== $what" -ForegroundColor Cyan
    # Native tools log progress to stderr; PowerShell 5.1 would turn that into errors under
    # 'Stop' when output is redirected. Judge them by their exit code instead.
    $ErrorActionPreference = 'Continue'
    & $cmd 2>&1 | ForEach-Object { "$_" }
    $code = $LASTEXITCODE
    $ErrorActionPreference = 'Stop'
    if ($code) { throw "$what failed (exit $code)" }
}

if (-not (Test-Path $py)) { throw 'No .venv: run .\setup.ps1 first.' }
$version = ((Get-Content (Join-Path $mft 'Cargo.toml')) -match '^version\s*=' | Select-Object -First 1) -replace '.*"(.+)".*', '$1'
Write-Host "Snow Globe $version" -ForegroundColor Green

# 1. mft-tree.exe: static C runtime (see ..\MFT\.cargo\config.toml), checked from its import table
Invoke-Step 'cargo build --release' { Push-Location $mft; try { cargo build --release } finally { Pop-Location } }
$tool = Join-Path $mft 'target\release\mft-tree.exe'
Invoke-Step 'check mft-tree.exe needs no VC++ runtime' { & $py (Join-Path $viewer 'packaging\pe_imports.py') $tool --forbid vcruntime --forbid msvcp }

# 2. SnowGlobe.exe
New-Item -ItemType Directory -Force $work | Out-Null
$entry = Join-Path $viewer 'packaging\entry.py'
$icon = Join-Path $viewer 'assets\snowglobe.ico'
$shaders = Join-Path $viewer 'snowglobe\shaders'
$assets = Join-Path $viewer 'assets'
$mftview = Join-Path $mft 'viewer'

if ($Nuitka) {
    Invoke-Step 'install nuitka' { & $py -m pip install -q -r (Join-Path $viewer 'requirements.txt') nuitka }
    Invoke-Step 'nuitka' {
        $env:PYTHONPATH = "$viewer;$mftview"
        & $py -m nuitka --onefile --assume-yes-for-downloads --windows-console-mode=disable `
            --windows-icon-from-ico="$icon" --product-name='Snow Globe' --file-version=$version `
            --product-version=$version --file-description='Snow Globe: Christmas viewer for mft-tree swarm runs' `
            --include-package=snowglobe --include-module=mftview --include-package-data=arcade `
            --include-data-dir="$shaders=snowglobe\shaders" --include-data-dir="$assets=assets" `
            --output-dir="$work\nuitka" --output-filename=SnowGlobe.exe "$entry"
    }
    $game = Join-Path $work 'nuitka\SnowGlobe.exe'
} else {
    Invoke-Step 'install pyinstaller' { & $py -m pip install -q -r (Join-Path $viewer 'requirements-build.txt') }
    $versionFile = Join-Path $work 'version_info.txt'
    Invoke-Step 'version resource' { & $py (Join-Path $viewer 'packaging\version_file.py') $version $versionFile }
    Invoke-Step 'pyinstaller' {
        & $py -m PyInstaller --noconfirm --clean --onefile --noupx --windowed --name SnowGlobe `
            --icon "$icon" --version-file "$versionFile" --paths "$viewer" --paths "$mftview" `
            --add-data "$shaders;snowglobe\shaders" --add-data "$assets;assets" `
            --workpath "$work\pyinstaller" --specpath "$work" --distpath "$work\dist" "$entry"
    }
    $game = Join-Path $work 'dist\SnowGlobe.exe'
}

# 3. Release folder and zip
$out = (Join-Path $viewer "..\dist\SnowGlobe-$version")
if (Test-Path $out) { Remove-Item -Recurse -Force $out }
New-Item -ItemType Directory -Force $out | Out-Null
Copy-Item $game, $tool, (Join-Path $viewer 'packaging\README.txt') $out
$zip = "$out.zip"
if (Test-Path $zip) { Remove-Item -Force $zip }
Compress-Archive -Path (Join-Path $out '*') -DestinationPath $zip
$out = (Resolve-Path $out).Path
Write-Host "`nDone:" -ForegroundColor Green
Get-ChildItem $out | ForEach-Object { '  {0,-16} {1,8:N1} MB' -f $_.Name, ($_.Length / 1MB) }
Write-Host "  $((Resolve-Path $zip).Path)"
