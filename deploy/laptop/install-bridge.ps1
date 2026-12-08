<#
  install-bridge.ps1 — makes a workshop laptop the tunnel end for its face terminals. Run ONCE as Administrator:

    powershell -ExecutionPolicy Bypass -File .\install-bridge.ps1 `
      -WorkshopNumber 5 -ServerPublicKey "<from the server admin>" `
      -Server "gateway.example.com" `
      -Terminals "8081=192.168.1.50","8082=192.168.1.51"

  What it does (nothing else on the laptop changes):
    1. Installs WireGuard silently from the official site (signature checked).
    2. Makes the laptop's own key HERE — the private key never leaves this laptop. Prints the PUBLIC key: send
       that to the server admin (add-workshop.sh).
    3. Runs the tunnel as a hidden Windows service (starts with Windows, no icon, no window), carried inside
       HTTPS to the server (install-wstunnel.ps1) because some ISPs block plain WireGuard.
    4. Forwards tunnel ports to the terminals (8081 -> kirish, 8082 -> chiqish, ...).
    5. Firewall: those ports accept ONLY the server (10.8.0.1), and only on the tunnel interface. The ports
       listen only on the tunnel address, never on the workshop Wi-Fi.
    6. Keeps the laptop awake on mains power.
    7. Watchdog (install-watchdog.ps1): restarts the tunnel when it goes quiet for 3 minutes.
  Undo everything: uninstall-bridge.ps1.
#>
param(
  [Parameter(Mandatory)] [ValidateRange(2, 254)] [int] $WorkshopNumber,
  [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9+/]{43}=$')] [string] $ServerPublicKey,
  [Parameter(Mandatory)] [string[]] $Terminals,                         # "<port>=<terminal IP>"
  [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9.-]+$')] [string] $Server,   # your gateway host, no port
  [string] $WireGuardMsi = 'https://download.wireguard.com/windows-client/wireguard-amd64-0.5.3.msi'
)
$ErrorActionPreference = 'Stop'

$me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Run as Administrator.' }

# check the terminal list first, so nothing is installed on a typo
# (powershell -File passes "a","b" as one string "a,b": split it back)
$Terminals = @($Terminals | ForEach-Object { $_ -split ',' } | ForEach-Object { $_.Trim() } | Where-Object { $_ })
$map = foreach ($t in $Terminals) {
  if ($t -notmatch '^(\d{4,5})=(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})$') { throw "Bad terminal entry: $t (use 8081=192.168.1.50)" }
  [pscustomobject]@{ Port = [int]$Matches[1]; Ip = $Matches[2] }
}
$address = "10.8.$WorkshopNumber.2"

# 1. WireGuard (official installer, signature must be WireGuard LLC)
$wgExe = "$env:ProgramFiles\WireGuard\wireguard.exe"
if (-not (Test-Path $wgExe)) {
  $msi = Join-Path $env:TEMP 'wireguard.msi'
  Invoke-WebRequest $WireGuardMsi -OutFile $msi -UseBasicParsing
  $sig = Get-AuthenticodeSignature $msi
  if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'WireGuard LLC') {
    Remove-Item $msi -Force; throw 'WireGuard installer signature check failed - not installed.'
  }
  Start-Process msiexec.exe -Wait -ArgumentList "/i `"$msi`" /qn DO_NOT_LAUNCH=1"
  Remove-Item $msi -Force
}
$wg = "$env:ProgramFiles\WireGuard\wg.exe"

# 2. The laptop's own key, in a folder only SYSTEM and Administrators can read
$dir = 'C:\ProgramData\TerminalBridge'
if (Test-Path $dir) {
  # someone could have made this folder earlier with their own rights: take it back before using it
  icacls $dir /setowner '*S-1-5-32-544' /T /C | Out-Null
  icacls $dir /reset /T /C | Out-Null
} else {
  New-Item -ItemType Directory $dir | Out-Null
}
icacls $dir /inheritance:r /grant:r '*S-1-5-18:(OI)(CI)F' '*S-1-5-32-544:(OI)(CI)F' | Out-Null
$private = (& $wg genkey).Trim()
$public = ($private | & $wg pubkey).Trim()
$conf = @"
[Interface]
PrivateKey = $private
Address = $address/32

[Peer]
PublicKey = $ServerPublicKey
Endpoint = 127.0.0.1:51820
AllowedIPs = 10.8.0.1/32
PersistentKeepalive = 25
"@
$confPath = Join-Path $dir 'tgw.conf'
Set-Content -Path $confPath -Value $conf -Encoding ascii
icacls $confPath /inheritance:r /grant:r '*S-1-5-18:F' '*S-1-5-32-544:F' | Out-Null
Remove-Variable private, conf

# 3. Tunnel as a hidden service; remove the tray/manager UI
& $wgExe /uninstalltunnelservice tgw 2>$null
& $wgExe /installtunnelservice $confPath
& $wgExe /uninstallmanagerservice 2>$null
# ...inside HTTPS: WireGuard reaches the server through the local wstunnel end on 127.0.0.1:51820
& (Join-Path $PSScriptRoot 'install-wstunnel.ps1') -Server $Server

# 4. Forward tunnel ports to the terminals (Windows' built-in port proxy), listening on the tunnel address only
Set-Service iphlpsvc -StartupType Automatic
foreach ($m in $map) {
  netsh interface portproxy delete v4tov4 listenaddress=$address listenport=$($m.Port) 2>$null | Out-Null
  netsh interface portproxy add v4tov4 listenaddress=$address listenport=$($m.Port) connectaddress=$($m.Ip) connectport=80 | Out-Null
}
# The port proxy can only listen once the tunnel address exists. At every start: wait for the tunnel (up to
# 5 minutes), then restart the port proxy service. Runs as SYSTEM, hidden.
$wait = "for(`$i=0;`$i -lt 60;`$i++){if(Get-NetIPAddress -IPAddress '$address' -ErrorAction SilentlyContinue){Restart-Service iphlpsvc;break};Start-Sleep 5}"
$action = New-ScheduledTaskAction -Execute 'powershell.exe' -Argument "-NoProfile -WindowStyle Hidden -Command `"$wait`""
Register-ScheduledTask -TaskName 'Terminal bridge' -Action $action -Trigger (New-ScheduledTaskTrigger -AtStartup) `
  -User 'SYSTEM' -RunLevel Highest -Force | Out-Null
Start-ScheduledTask -TaskName 'Terminal bridge'

# 5. Firewall: only the server, only on the tunnel interface
Get-NetFirewallRule -DisplayName 'Terminal bridge' -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName 'Terminal bridge' -Direction Inbound -Protocol TCP -Action Allow -Profile Any `
  -InterfaceAlias 'tgw' -LocalAddress $address -LocalPort ($map.Port) -RemoteAddress 10.8.0.1 | Out-Null

# 6. Never sleep on mains power
powercfg /change standby-timeout-ac 0
powercfg /change hibernate-timeout-ac 0

# 7. Watchdog: restart the tunnel when the ISP or router drops its path
& (Join-Path $PSScriptRoot 'install-watchdog.ps1')

Write-Host ''
Write-Host 'Done. Send this PUBLIC key to the server admin (it is safe to share):' -ForegroundColor Green
Write-Host "  $public"
Write-Host "Workshop address in the tunnel: $address"
foreach ($m in $map) { Write-Host "  http://${address}:$($m.Port)  ->  $($m.Ip)" }
