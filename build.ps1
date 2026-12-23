$ErrorActionPreference = 'Stop'
$net = Join-Path $env:WINDIR 'Microsoft.NET\Framework64\v4.0.30319'
Push-Location (Join-Path $PSScriptRoot 'PdfDesk')
try {
    & "$net\csc.exe" /nologo /target:winexe /optimize+ /platform:x64 /codepage:65001 /out:PdfDesk.exe /win32icon:Desk.ico /resource:Main.xaml,Main.xaml /resource:Channel.xaml,Channel.xaml "/r:$net\WPF\PresentationFramework.dll" "/r:$net\WPF\PresentationCore.dll" "/r:$net\WPF\WindowsBase.dll" /r:System.Xaml.dll /r:System.Web.Extensions.dll /r:System.Security.dll Desk.cs
    if ($LASTEXITCODE) { throw 'Build failed. Close Yiye and check .NET Framework 4.8.' }
} finally { Pop-Location }
