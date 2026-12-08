<#
  install-watchdog.ps1 — restarts the tunnel by itself when it goes quiet. Run as Administrator.
  install-bridge.ps1 runs it too; run it alone on a laptop that already has the bridge:

    powershell -ExecutionPolicy Bypass -File .\install-watchdog.ps1

  Why: the internet line or the HTTPS connection can drop, and a stuck tunnel may not recover by itself.
  Every 2 minutes this checks that the HTTPS tunnel (wstunnel) task runs and the last WireGuard handshake
  (renewed at least every 2 minutes while it works). If the handshake is older than 3 minutes, or the tunnel
  service is stopped, it restarts wstunnel and the tunnel, then the port proxy. Each restart is logged to
  C:\ProgramData\TerminalBridge\watchdog.log.
#>
$ErrorActionPreference = 'Stop'

$me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw 'Run as Administrator.' }

$dir = 'C:\ProgramData\TerminalBridge'   # SYSTEM and Administrators only (install-bridge.ps1 set this)
if (-not (Test-Path (Join-Path $dir 'tgw.conf'))) { throw 'The bridge is not installed: run install-bridge.ps1 first.' }

$watchdog = @'
$ErrorActionPreference = 'SilentlyContinue'
$wg  = "$env:ProgramFiles\WireGuard\wg.exe"
$svc = 'WireGuardTunnel$tgw'
$log = 'C:\ProgramData\TerminalBridge\watchdog.log'
$ws  = 'Terminal bridge wstunnel'
function Log($m) {
  if ((Test-Path $log) -and (Get-Item $log).Length -gt 1MB) { Move-Item $log "$log.old" -Force }
  Add-Content $log "$(Get-Date -Format s) $m"
}

$s = Get-Service $svc
if (-not $s) { exit }
$t = Get-ScheduledTask $ws
if ($t -and $t.State -ne 'Running') { Start-ScheduledTask $ws; Log 'HTTPS tunnel (wstunnel) was not running: started it' }
if ($s.Status -ne 'Running') {
  Start-Service $svc
  Log 'tunnel service was stopped: started it'
} else {
  $line = @(& $wg show tgw latest-handshakes) | Select-Object -First 1
  $last = [long](($line -split '\s+')[1])
  $age  = [DateTimeOffset]::UtcNow.ToUnixTimeSeconds() - $last
  if ($last -gt 0 -and $age -le 180) { exit }        # healthy
  if ($t) { Stop-ScheduledTask $ws; Get-Process wstunnel | Stop-Process -Force; Start-ScheduledTask $ws }
  Restart-Service $svc -Force
  Log "no handshake for $(if ($last -eq 0) { 'ever' } else { "$age s" }): tunnel restarted"
}
# the port proxy listens on the tunnel address: restart it once that address is back (up to 1 minute)
for ($i = 0; $i -lt 12; $i++) {
  if (Get-NetIPAddress -InterfaceAlias 'tgw' -AddressFamily IPv4) { Restart-Service iphlpsvc; break }
  Start-Sleep 5
}
'@
$path = Join-Path $dir 'watchdog.ps1'
Set-Content -Path $path -Value $watchdog -Encoding ascii
icacls $path /inheritance:r /grant:r '*S-1-5-18:F' '*S-1-5-32-544:F' | Out-Null

# every 2 minutes, and 3 minutes after each start of Windows (not at once: the tunnel needs time for its first handshake)
$action  = New-ScheduledTaskAction -Execute 'powershell.exe' `
  -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$path`""
$every   = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(2) -RepetitionInterval (New-TimeSpan -Minutes 2)
$startup = New-ScheduledTaskTrigger -AtStartup
$startup.Delay = 'PT3M'
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable `
  -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 3)
Register-ScheduledTask -TaskName 'Terminal bridge watchdog' -Action $action -Trigger $every, $startup `
  -Settings $settings -User 'SYSTEM' -RunLevel Highest -Force | Out-Null

Write-Host 'Watchdog installed: checks the tunnel every 2 minutes. Log: C:\ProgramData\TerminalBridge\watchdog.log' -ForegroundColor Green
