$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$LogDir = Join-Path $Root "data\logs"
Write-Output "=== AETHERIA DIAGNOSTICS ==="
Get-CimInstance Win32_Process -Filter "Name LIKE 'python%' AND CommandLine LIKE '%server.py%'" -ErrorAction SilentlyContinue | ForEach-Object {
  $gp = Get-Process -Id $_.ProcessId -ErrorAction SilentlyContinue
  if ($gp) {
    Write-Output "Process: $($gp.ProcessName) PID=$($gp.Id) | RAM=$([math]::Round($gp.WorkingSet64/1MB,1))MB | Peak=$([math]::Round($gp.PeakWorkingSet64/1MB,1))MB | CPU=$([math]::Round($gp.CPU,2))s | Threads=$($gp.Threads.Count) | Handles=$($gp.HandleCount)"
  }
}
$bat = Get-CimInstance -ClassName Win32_Battery -ErrorAction SilentlyContinue
if ($bat) {
  Write-Output "Power  : Battery charge=$($bat.EstimatedChargeRemaining)% | Status=$($bat.BatteryStatus) (1=discharging, 2=AC)"
} else {
  Write-Output "Power  : AC / no battery sensor reported"
}
try {
  $perf = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/perf" -TimeoutSec 4
  Write-Output "Perf   : rev=$($perf.snapshot_revision) | workers=$($perf.workers) | cached_events=$($perf.events_cached) | snapshot_age_ms=$($perf.snapshot_age_ms)"
} catch {
  Write-Output "Perf   : API unreachable"
}
$errLog = Join-Path $LogDir "aetheria_err.log"
if (Test-Path $errLog) {
  Write-Output "Last stderr lines:"
  Get-Content $errLog -Tail 10 -ErrorAction SilentlyContinue
}
