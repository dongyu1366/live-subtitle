# Compile Overlay.cs with the csc.exe built into Windows (no install needed).
$csc = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
$wpf = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319\WPF"
$fw  = "$env:WINDIR\Microsoft.NET\Framework64\v4.0.30319"
$out = Join-Path $env:LOCALAPPDATA "LiveSubtitle"
New-Item -ItemType Directory -Force $out | Out-Null
& $csc /nologo /target:winexe /out:"$out\overlay.exe" `
  /r:"$wpf\PresentationFramework.dll" /r:"$wpf\PresentationCore.dll" /r:"$wpf\WindowsBase.dll" `
  /r:"$fw\System.Xaml.dll" /r:"$fw\System.Drawing.dll" /r:"$fw\System.Windows.Forms.dll" `
  /r:"$fw\System.Net.Http.dll" /r:"$fw\System.Web.Extensions.dll" `
  "$PSScriptRoot\Overlay.cs"
if ($LASTEXITCODE -eq 0) { "built: $out\overlay.exe" }
