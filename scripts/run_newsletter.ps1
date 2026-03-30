param(
    [switch]$DryRun
)

$projectRoot = Resolve-Path (Join-Path $PSScriptRoot "..")
$pythonPath = (Get-Command python -ErrorAction Stop).Source
$outputDir = Join-Path $projectRoot "outputs"
$logPath = Join-Path $outputDir "scheduler.log"

New-Item -ItemType Directory -Force -Path $outputDir | Out-Null

$arguments = @((Join-Path $projectRoot "newsletter.py"))
if ($DryRun) {
    $arguments += "--dry-run"
}

Push-Location $projectRoot
try {
    & $pythonPath @arguments *>> $logPath
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
