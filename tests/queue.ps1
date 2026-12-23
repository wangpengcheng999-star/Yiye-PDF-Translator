# Run actual WPF controls against a simulated worker using a fresh test folder.
$ErrorActionPreference='Stop'
$root=Split-Path $PSScriptRoot -Parent
$net=Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
$python=Join-Path $root 'server\zotero-pdf2zh-next-venv\Scripts\python.exe'
$sandbox=Join-Path ([IO.Path]::GetTempPath()) ('Yiye-test-'+[guid]::NewGuid().ToString('N'))
New-Item -ItemType Directory -Path $sandbox | Out-Null
Copy-Item -LiteralPath "$root\PdfDesk\PdfDesk.exe" -Destination $sandbox
Copy-Item -LiteralPath "$PSScriptRoot\fake_worker.py" -Destination "$sandbox\worker.py"
foreach ($i in 2..7) {
    foreach ($s in "0$i sample","result_0$i","double_0$i") {
        [IO.File]::WriteAllText((Join-Path $sandbox ($s+'.pdf')), 'Mock fixture')
    }
}
Push-Location $sandbox
try {
    & "$net\csc.exe" /nologo /target:exe /platform:x64 /codepage:65001 /out:QueueFlow.exe "/r:$net\WPF\PresentationFramework.dll" "/r:$net\WPF\PresentationCore.dll" "/r:$net\WPF\WindowsBase.dll" /r:System.Xaml.dll "$PSScriptRoot\QueueFlow.cs"
    if ($LASTEXITCODE) { throw 'Test compile failed' }
    & "$sandbox\QueueFlow.exe" $python
    if ($LASTEXITCODE) { throw 'One or more UI tests failed.' }
    Write-Host "Test snapshots: $sandbox"
} finally { Pop-Location }
