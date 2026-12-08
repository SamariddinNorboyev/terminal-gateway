<#
  install-wstunnel.ps1 — carries the WireGuard tunnel inside HTTPS. Run as Administrator.
  install-bridge.ps1 runs it too; run it alone on a laptop that already has the bridge:

    powershell -ExecutionPolicy Bypass -File .\install-wstunnel.ps1 -Server terminal.example.com

  Why: some ISPs detect and block plain WireGuard. wstunnel (pinned version, checksum checked) opens an ordinary
  HTTPS connection to the server (wss://<server>/tgw-tunnel/..., certificate verified) and WireGuard runs inside it.
  WireGuard then talks to 127.0.0.1:51820 on this laptop instead of the server directly; keys and tunnel
  addresses don't change. Runs as a hidden SYSTEM task at startup and is restarted if it stops.

  Windows Defender flags tunnel tools like wstunnel and deletes them. Exclude ONLY its own folder first (it is
  inside the bridge folder, which only SYSTEM and Administrators can write to); uninstall-bridge.ps1 removes it:
    Add-MpPreference -ExclusionPath 'C:\ProgramData\TerminalBridge\wstunnel'
#>
param(
  [Parameter(Mandatory)] [ValidatePattern('^[A-Za-z0-9.-]+$')] [string] $Server   # your gateway host, no port
)
$ErrorActionPreference = 'Stop'

$me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Run as Administrator.' }

$dir = 'C:\ProgramData\TerminalBridge'   # SYSTEM and Administrators only (install-bridge.ps1 set this)
$confPath = Join-Path $dir 'tgw.conf'
if (-not (Test-Path $confPath)) { throw 'The bridge is not installed: run install-bridge.ps1 first.' }

$version = '11.1.0'
$sha256 = 'B271D076FBBA92FE3D8C9B7612BF17F4AC905D68614A6C40DEBD73107883D75E'   # wstunnel_11.1.0_windows_amd64.tar.gz
$url = "https://github.com/erebe/wstunnel/releases/download/v$version/wstunnel_${version}_windows_amd64.tar.gz"
$task = 'Terminal bridge wstunnel'
$bin = Join-Path $dir 'wstunnel'
$exe = Join-Path $bin 'wstunnel.exe'
if ((Get-MpPreference).ExclusionPath -notcontains $bin) {
  throw "Windows Defender would delete wstunnel. Run first: Add-MpPreference -ExclusionPath '$bin'"
}

# 1. Download, check, unpack (Windows' own tar) - all inside the excluded folder
if (-not (Test-Path $bin)) { New-Item -ItemType Directory $bin | Out-Null }
$tmp = Join-Path $bin ('download-' + [guid]::NewGuid())
New-Item -ItemType Directory $tmp | Out-Null
try {
  $tgz = Join-Path $tmp 'w.tar.gz'
  Invoke-WebRequest $url -OutFile $tgz -UseBasicParsing
  if ((Get-FileHash $tgz -Algorithm SHA256).Hash -ne $sha256) { throw 'wstunnel checksum mismatch - nothing installed.' }
  tar -xzf $tgz -C $tmp
  $found = Get-ChildItem $tmp -Recurse -Filter 'wstunnel.exe' | Select-Object -First 1
  if (-not $found) { throw 'wstunnel.exe not found in the archive.' }
  Stop-ScheduledTask -TaskName $task -ErrorAction SilentlyContinue
  Get-Process wstunnel -ErrorAction SilentlyContinue | Stop-Process -Force
  Start-Sleep 1
  Copy-Item $found.FullName $exe -Force
} finally {
  Remove-Item $tmp -Recurse -Force -ErrorAction SilentlyContinue
}

# 2. Hidden SYSTEM task: start at boot, restart every minute if it stops
$arguments = "client --tls-verify-certificate -L `"udp://127.0.0.1:51820:127.0.0.1:51820?timeout_sec=0`" " +
             "--http-upgrade-path-prefix tgw-tunnel wss://${Server}:443"
$action = New-ScheduledTaskAction -Execute $exe -Argument $arguments
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
  -MultipleInstances IgnoreNew -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1)
Register-ScheduledTask -TaskName $task -Action $action -Trigger (New-ScheduledTaskTrigger -AtStartup) `
  -Settings $settings -User 'SYSTEM' -RunLevel Highest -Force | Out-Null
Start-ScheduledTask -TaskName $task

# 3. WireGuard goes to the local tunnel end. Only the Endpoint line changes; the key stays.
$conf = Get-Content $confPath -Raw
$want = 'Endpoint = 127.0.0.1:51820'
if ($conf -notmatch "(?m)^$([regex]::Escape($want))\s*$") {
  $conf = $conf -replace '(?m)^Endpoint = .*$', $want
  Set-Content -Path $confPath -Value $conf -Encoding ascii -NoNewline
  $wgExe = "$env:ProgramFiles\WireGuard\wireguard.exe"
  & $wgExe /uninstalltunnelservice tgw
  Start-Sleep 3
  & $wgExe /installtunnelservice $confPath
  # the tunnel adapter was recreated: point the firewall rule at it again (same limits)
  Get-NetFirewallRule -DisplayName 'Terminal bridge' -ErrorAction SilentlyContinue | Set-NetFirewallRule -InterfaceAlias 'tgw'
  # the port proxy listens on the tunnel address: restart it once that address is back (up to 1 minute)
  for ($i = 0; $i -lt 12; $i++) {
    Start-Sleep 5
    if (Get-NetIPAddress -InterfaceAlias 'tgw' -AddressFamily IPv4 -ErrorAction SilentlyContinue) { Restart-Service iphlpsvc; break }
  }
}

Write-Host "HTTPS tunnel installed: WireGuard now goes through wss://${Server}/tgw-tunnel/" -ForegroundColor Green
