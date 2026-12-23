param([switch]$NoShortcut, [switch]$SkipWarmup, [string]$Python)
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot -Parent
$personalGlossary=Join-Path $root 'PdfDesk\术语表.tsv'
if (!(Test-Path -LiteralPath $personalGlossary)) {
    [System.IO.File]::Copy((Join-Path $root 'PdfDesk\glossary.example.tsv'), $personalGlossary, $false)
}
$envDir=Join-Path $root 'server\zotero-pdf2zh-next-venv'
$py=Join-Path $envDir 'Scripts\python.exe'
if (!(Test-Path -LiteralPath $py)) {
    if (!$Python) {
        if (Get-Command py.exe -ErrorAction SilentlyContinue) {
            $Python=& py.exe -3.12 -c 'import sys; print(sys.executable)'
        } elseif (Get-Command python.exe -ErrorAction SilentlyContinue) {
            $Python=(Get-Command python.exe).Source
        }
    }
    if (!$Python) { throw 'Install 64-bit Python 3.12 with the Python launcher, then retry.' }
    & $Python -c 'import sys; assert sys.version_info[:2] == (3,12) and sys.maxsize > 2**32'
    if ($LASTEXITCODE) {throw '64-bit Python 3.12 required.'}
    & $Python -m venv $envDir
    if ($LASTEXITCODE) { throw 'Failed to create the virtual environment.' }
}
& $py -I -c 'import sys; assert sys.version_info[:2] == (3,12) and sys.maxsize > 2**32'
if ($LASTEXITCODE) {throw 'Use an empty installation folder and 64-bit Python 3.12.'}
& $py -I -m pip install -r (Join-Path $root 'requirements-win-py312.txt')
if ($LASTEXITCODE) { throw 'Dependency installation failed.' }
# BabelDOC provides headless OpenCV. Do not add the GUI variant over the same cv2 files.
& $py -I -m pip install --no-deps rapidocr-onnxruntime==1.4.4
if ($LASTEXITCODE) { throw 'RapidOCR installation failed.' }
& $py -I -B -X utf8 (Join-Path $root 'tests\smoke.py')
if ($LASTEXITCODE) { throw 'Check the Python environment.' }
if (!$SkipWarmup) {
    & (Join-Path $envDir 'Scripts\babeldoc.exe') --warmup
    if ($LASTEXITCODE) { throw 'BabelDOC assets not ready. Check the connection and rerun setup.' }
}
& (Join-Path $root 'build.ps1')
if (!$NoShortcut) {
    $name=([string][char]0x8bd1)+[char]0x9875+' - PDF '+[char]0x7ffb+[char]0x8bd1
    $desktop=[Environment]::GetFolderPath('Desktop')
    $linkPath=Join-Path $desktop ($name+'.lnk')
    if (Test-Path -LiteralPath $linkPath) {
        Write-Host 'Existing shortcut preserved. Use PdfDesk\PdfDesk.exe to start this copy.'
    } else {
        $lnk=(New-Object -ComObject WScript.Shell).CreateShortcut($linkPath)
        $lnk.TargetPath=Join-Path $root 'PdfDesk\PdfDesk.exe'
        $lnk.WorkingDirectory=Join-Path $root 'PdfDesk'
        $lnk.Save()
    }
}
