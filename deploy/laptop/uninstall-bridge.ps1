<#
  uninstall-bridge.ps1 — removes everything install-bridge.ps1 added. Run as Administrator.
    powershell -ExecutionPolicy Bypass -File .\uninstall-bridge.ps1 [-RemoveWireGuard]
#>
param([switch] $RemoveWireGuard)
$ErrorActionPreference = 'Continue'
$wgExe = "$env:ProgramFiles\WireGuard\wireguard.exe"

if (Test-Path $wgExe) { & $wgExe /uninstalltunnelservice tgw }
Unregister-ScheduledTask -TaskName 'Terminal bridge' -Confirm:$false -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName 'Terminal bridge watchdog' -Confirm:$false -ErrorAction SilentlyContinue
Stop-ScheduledTask -TaskName 'Terminal bridge wstunnel' -ErrorAction SilentlyContinue
Unregister-ScheduledTask -TaskName 'Terminal bridge wstunnel' -Confirm:$false -ErrorAction SilentlyContinue
Get-Process wstunnel -ErrorAction SilentlyContinue | Stop-Process -Force
Get-NetFirewallRule -DisplayName 'Terminal bridge' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
# only our port proxies: listening on the tunnel address 10.8.x.2; others are left alone
netsh interface portproxy show v4tov4 | Select-String '^\s*(10\.8\.\d{1,3}\.2)\s+(\d+)\s' | ForEach-Object {
  $g = $_.Matches[0].Groups
  netsh interface portproxy delete v4tov4 listenaddress=$($g[1].Value) listenport=$($g[2].Value) | Out-Null
}
Remove-Item 'C:\ProgramData\TerminalBridge' -Recurse -Force -ErrorAction SilentlyContinue
Remove-MpPreference -ExclusionPath 'C:\ProgramData\TerminalBridge\wstunnel' -ErrorAction SilentlyContinue

if ($RemoveWireGuard) {
  $app = Get-CimInstance Win32_Product -Filter "Name LIKE 'WireGuard%'"
  if ($app) { Invoke-CimMethod -InputObject $app -MethodName Uninstall | Out-Null }
}
Write-Host 'Terminal bridge removed.'
