$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$PidFile = Join-Path $Root "data\aetheria.pid"
$stopped = $false

if (Test-Path $PidFile) {
  $oldPid = Get-Content $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($oldPid -match '^\d+$') {
    $wp = Get-CimInstance Win32_Process -Filter "ProcessId = $([int]$oldPid)" -ErrorAction SilentlyContinue
    if ($wp -and $wp.Name -like 'python*' -and $wp.CommandLine -like '*server.py*') {
      Stop-Process -Id ([int]$oldPid) -Force -ErrorAction SilentlyContinue
      Write-Output "Stopped Aetheria (PID $oldPid)."
      $stopped = $true
    }
  }
  Remove-Item $PidFile -Force -ErrorAction SilentlyContinue
}

Get-CimInstance Win32_Process -Filter "Name LIKE 'python%' AND CommandLine LIKE '%server.py%'" -ErrorAction SilentlyContinue | ForEach-Object {
  Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue
  Write-Output "Stopped stray Aetheria process (PID $($_.ProcessId))."
  $stopped = $true
}

if (-not $stopped) {
  Write-Output "No running Aetheria process found."
}
