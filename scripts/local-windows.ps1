param(
  [string]$PgBin = $env:PG_BIN,
  [switch]$Prepare,
  [switch]$PrepareOnly
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath (Split-Path -Parent $PSScriptRoot)
if (-not $PgBin) {
  $PgBin = @('D:\postgresql\postgresql\bin', 'C:\Program Files\PostgreSQL\17\bin') |
    Where-Object { Test-Path -LiteralPath (Join-Path $_ 'pg_ctl.exe') } | Select-Object -First 1
}
if ($PgBin) { $env:PG_BIN=$PgBin }
else { Get-Command pg_ctl.exe -ErrorAction Stop | Out-Null }
function Invoke-StBuilderStep([string]$Action) {
  & node.exe scripts/local.mjs $Action
  if ($LASTEXITCODE -ne 0) { throw "stBuilder stage failed: $Action" }
}
if ($Prepare -or $PrepareOnly) {
  foreach ($dir in 'st_builder_backend','st_builder_frontend_next','checks') {
    Push-Location -LiteralPath $dir
    try {
      & npm.cmd ci --no-audit --no-fund
      if ($LASTEXITCODE -ne 0) { throw "npm ci failed in $dir" }
    } finally { Pop-Location }
  }
  Invoke-StBuilderStep 'setup'
  Invoke-StBuilderStep 'build'
}
if (-not $PrepareOnly) {
  if (-not (Test-Path 'st_builder_frontend_next/.next/BUILD_ID') -or
      -not (Test-Path 'st_builder_backend/dist/main.js')) {
    throw 'Run .\scripts\local-windows.ps1 -Prepare first.'
  }
  Write-Host 'stBuilder: http://localhost:3001  |  Ctrl+C to stop'
  Invoke-StBuilderStep 'start'
}
