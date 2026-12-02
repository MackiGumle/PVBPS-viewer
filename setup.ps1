<#
.SYNOPSIS
  Creates or updates .venv for the snow globe viewer and links mftview from the MFT repo.
  Nothing is installed outside .venv.

.EXAMPLE
  .\setup.ps1
  .\.venv\Scripts\python -m snowglobe $env:TEMP\mftlive
#>
param([string]$Python = 'python')
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$venv = Join-Path $here '.venv'

if (-not (Test-Path (Join-Path $venv 'Scripts\python.exe'))) {
    & $Python -m venv $venv
}
$py = Join-Path $venv 'Scripts\python.exe'
& $py -m pip install --quiet --disable-pip-version-check -r (Join-Path $here 'requirements.txt')

# mftview.py lives in the MFT repo; a .pth file puts its folder on sys.path (no copy).
$mftview = [IO.Path]::GetFullPath((Join-Path $here '..\MFT\viewer'))
if (-not (Test-Path (Join-Path $mftview 'mftview.py'))) { throw "mftview.py not found in $mftview" }
$site = & $py -c "import sysconfig; print(sysconfig.get_paths()['purelib'])"
Set-Content -Path (Join-Path $site 'mftview.pth') -Value $mftview -Encoding ascii

& $py -c "import arcade, mftview; print('arcade', arcade.version.VERSION, '| mftview from', mftview.__file__)"
