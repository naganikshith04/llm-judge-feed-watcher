# PowerShell equivalent of `make dev`: seeds demo data, then starts demo feed server, API and dashboard.
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$env:WATCHER_DB_PATH = Join-Path $root "watcher.db"
$env:WATCHER_SSRF_ALLOWLIST = "127.0.0.1"
$env:WATCHER_MIN_HOST_INTERVAL_S = "0"

Push-Location (Join-Path $root "backend")
python -m watcher.seed
$demo = Start-Process python -ArgumentList "-m", "watcher.seed", "--serve-only" -PassThru -NoNewWindow
$api = Start-Process python -ArgumentList "-m", "uvicorn", "watcher.api:create_app", "--factory", "--host", "127.0.0.1", "--port", "8000" -PassThru -NoNewWindow
Pop-Location

try {
  Push-Location (Join-Path $root "web")
  npm run dev
} finally {
  Pop-Location
  Stop-Process -Id $demo.Id, $api.Id -ErrorAction SilentlyContinue
}
