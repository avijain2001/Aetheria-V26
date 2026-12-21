# Aetheria V26 — Local Tailscale HTTPS Launcher (Private Mobile Testing)
# Configures Tailscale Serve (private tailnet HTTPS) -> http://127.0.0.1:8000
# Never fabricates a hostname; reads the actual Self.DNSName from Tailscale.

$ErrorActionPreference = "Stop"

if (-not (Get-Command tailscale -ErrorAction SilentlyContinue)) {
    Write-Error "Tailscale CLI not found. Install Tailscale for Windows first."
    exit 1
}

$statusJson = tailscale status --json | ConvertFrom-Json
if (-not $statusJson.Self -or -not $statusJson.Self.Online) {
    Write-Warning "Tailscale is not online yet. Ensure Tailscale is signed in and connected."
}

$dnsName = ($statusJson.Self.DNSName).TrimEnd('.')
if (-not $dnsName) {
    Write-Error "Could not determine Tailscale MagicDNS hostname. Enable MagicDNS in your Tailscale admin console."
    exit 1
}

Write-Host "Configuring Tailscale Serve (private HTTPS) -> http://127.0.0.1:8000 ..."
tailscale serve --bg http://127.0.0.1:8000

$httpsUrl = "https://$dnsName/"
try {
    Set-Clipboard -Value $httpsUrl
    Write-Host "Copied to clipboard: $httpsUrl" -ForegroundColor Green
} catch {
    Write-Host "Open on your iPhone/Android (connected to the same tailnet): $httpsUrl" -ForegroundColor Green
}

tailscale serve status
