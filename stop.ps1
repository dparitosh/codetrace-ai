[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$pidFile = Join-Path $PSScriptRoot '.runtime\services.json'
if (-not (Test-Path $pidFile)) { Write-Host 'No managed services found.'; return }
# Windows PowerShell 5.1 emits a JSON array as one object; assigning it first
# lets foreach enumerate the records on both 5.1 and 7+.
$records = Get-Content -LiteralPath $pidFile -Raw | ConvertFrom-Json
foreach ($record in $records) {
    $process = Get-Process -Id $record.pid -ErrorAction SilentlyContinue
    if ($process -and $process.StartTime.ToUniversalTime().Ticks.ToString() -eq $record.started) {
        & taskkill.exe /PID $process.Id /T /F | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Could not stop managed process $($process.Id). Service records have been retained." }
    }
}
Remove-Item -LiteralPath $pidFile
Write-Host 'CodeTrace services stopped.'
