param([string]$PythonPath, [string]$OutputDirectory)
$ErrorActionPreference = 'Stop'
$root = [IO.Path]::GetFullPath((Join-Path $PSScriptRoot '..'))
if (-not $PythonPath) { $PythonPath = Join-Path $root '.venv\Scripts\python.exe' }
if (-not $OutputDirectory) { $OutputDirectory = Join-Path $root 'dist\achievements' }
$out = [IO.Path]::GetFullPath($OutputDirectory)
$work = Join-Path $root 'build\achievements'
$bundle = Join-Path $out 'PBZ-Achievements'
$zip = Join-Path $out 'PBZ-Achievements-windows-x64.zip'
$base = (& $PythonPath -c 'import struct,sys; assert struct.calcsize("P") == 8; print(sys.base_prefix)').Trim()
if ($LASTEXITCODE -ne 0) { throw 'Windows x64 Python is required.' }

$installerArgs = @(
    '-m', 'PyInstaller', '--noconfirm', '--clean', '--onedir', '--windowed',
    '--name', 'PBZ-Achievements', '--distpath', $out, '--workpath', $work, '--specpath', $work,
    '--paths', $root, '--additional-hooks-dir', (Join-Path $PSScriptRoot 'hooks'),
    (Join-Path $root 'pbz_editor\achievement_app.py')
)
$originalPath = $env:PATH
$env:PATH = @((Split-Path -Parent $PythonPath), $base, (Join-Path $env:SystemRoot 'System32'), $env:SystemRoot) -join ';'
try {
    & $PythonPath @installerArgs
    if ($LASTEXITCODE -ne 0) { throw 'PyInstaller failed.' }
    $notices = @'
from importlib.metadata import distribution
from pathlib import Path
import shutil
import sys

licenses = Path(sys.argv[1]) / 'LICENSES'
licenses.mkdir(exist_ok=True)
shutil.copy2(Path(sys.base_prefix) / 'LICENSE.txt', licenses / 'Python-LICENSE.txt')
for name in ('PySide6_Essentials', 'shiboken6', 'pyinstaller'):
    package = distribution(name)
    for entry in package.files or ():
        if any(text in entry.name.lower() for text in ('license', 'copying', 'notice')):
            source = Path(package.locate_file(entry))
            if source.is_file():
                target = licenses / name / entry.name
                target.parent.mkdir(exist_ok=True)
                shutil.copy2(source, target)
'@
    $notices | & $PythonPath - $bundle
    if ($LASTEXITCODE -ne 0) { throw 'Could not collect third-party notices.' }
    Copy-Item -LiteralPath (Join-Path $root 'LICENSE') -Destination $bundle
    Copy-Item -LiteralPath (Join-Path $root 'legal\GPL-3.0-only.txt'),(Join-Path $root 'legal\LGPL-3.0-only.txt') -Destination (Join-Path $bundle 'LICENSES')
    Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'achievement-start.txt') -Destination (Join-Path $bundle 'START-HERE.txt')
    $files = Get-ChildItem -LiteralPath $bundle -Recurse -File
    if (-not ($files.Name -contains 'qwindows.dll')) { throw 'Missing Qt platform plugin.' }
    if ($files | Where-Object { $_.Name -match '^(steam_api|pbz_codec|oo2core)' -or $_.Extension -in '.sav','.pak','.utoc','.ucas' }) {
        throw 'The bundle contains a game resource or an unneeded codec.'
    }
    Compress-Archive -LiteralPath $bundle -DestinationPath $zip -Force
    $hash = (Get-FileHash -LiteralPath $zip -Algorithm SHA256).Hash.ToLowerInvariant()
    "$hash  $([IO.Path]::GetFileName($zip))" | Set-Content -LiteralPath (Join-Path $out 'SHA256SUMS.txt') -Encoding ascii
    Write-Host "Ready: $zip"
} finally {
    $env:PATH = $originalPath
}
