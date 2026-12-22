param(
  [ValidateSet("battery_saver","balanced","performance","")]
  [string]$Profile = "balanced",
  [int]$Port = 8000
)
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$DataDir = Join-Path $Root "data"
$LogDir = Join-Path $DataDir "logs"
$PidFile = Join-Path $DataDir "aetheria.pid"
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null

# Single-instance check with PID ownership verification (handles stale PID and PID reuse)
if (Test-Path $PidFile) {
  $oldPid = Get-Content $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($oldPid -match '^\d+$') {
    $wp = Get-CimInstance Win32_Process -Filter "ProcessId = $([int]$oldPid)" -ErrorAction SilentlyContinue
    if ($wp -and $wp.Name -like 'python*' -and $wp.CommandLine -like '*server.py*') {
      Write-Output "Aetheria is already running (PID $oldPid). Use Status_Aetheria.ps1 or Stop_Aetheria.ps1."
      exit 0
    } else {
      Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
    }
  }
}

# Rotate log if > 10 MB
$OutLog = Join-Path $LogDir "aetheria_out.log"
$ErrLog = Join-Path $LogDir "aetheria_err.log"
foreach ($lf in @($OutLog, $ErrLog)) {
  if ((Test-Path $lf) -and ((Get-Item $lf).Length -gt 10MB)) {
    Move-Item -Force $lf ($lf + ".bak")
  }
}

# Power-state auto hint (never overrides explicit battery_saver)
$battery = Get-CimInstance -ClassName Win32_Battery -ErrorAction SilentlyContinue
if ($battery -and $battery.BatteryStatus -eq 1 -and $Profile -eq "balanced") {
  Write-Output "Battery operation detected; starting with battery_saver profile."
  $Profile = "battery_saver"
}

$env:AETHERIA_RESOURCE_PROFILE = $Profile
$env:AETHERIA_PORT = "$Port"
$env:PYTHONUNBUFFERED = "1"

$PyExe = (Get-Command pythonw.exe -ErrorAction SilentlyContinue).Source
if (-not $PyExe) { $PyExe = (Get-Command python.exe -ErrorAction Stop).Source }

$p = Start-Process -FilePath $PyExe -ArgumentList (Join-Path $Root "server.py") `
  -WorkingDirectory $Root -WindowStyle Hidden `
  -RedirectStandardOutput $OutLog -RedirectStandardError $ErrLog -PassThru
$p.Id | Set-Content -Path $PidFile
Start-Sleep -Seconds 2
Write-Output "Aetheria started hidden (PID $($p.Id), Profile=$Profile, Port=$Port). Logs: $LogDir"
