$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
$PidFile = Join-Path $Root "data\aetheria.pid"
if (Test-Path $PidFile) {
  $p = Get-Content $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1
  if ($p -match '^\d+$' -and (Get-Process -Id ([int]$p) -ErrorAction SilentlyContinue)) {
    $gp = Get-Process -Id ([int]$p)
    $ram = [math]::Round($gp.WorkingSet64 / 1MB, 1)
    Write-Output "RUNNING | PID=$($gp.Id) | RAM=${ram}MB | CPU=$([math]::Round($gp.CPU,2))s | Threads=$($gp.Threads.Count)"
    try {
      $h = Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -TimeoutSec 4
      Write-Output "HEALTH  | ok=$($h.ok) | version=$($h.version) | ready=$($h.state.ready)"
    } catch {
      Write-Output "HEALTH  | unreachable ($($_.Exception.Message))"
    }
    exit 0
  }
}
Write-Output "STOPPED"
