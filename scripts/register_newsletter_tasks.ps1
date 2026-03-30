param(
    [string]$TaskPrefix = "Agentic AI Research Brief",
    [string]$RunAt = "07:00"
)

$runnerScript = Resolve-Path (Join-Path $PSScriptRoot "run_newsletter.ps1")
$action = New-ScheduledTaskAction `
    -Execute "powershell.exe" `
    -Argument "-NoProfile -ExecutionPolicy Bypass -File `"$runnerScript`""
$settings = New-ScheduledTaskSettingsSet `
    -StartWhenAvailable `
    -AllowStartIfOnBatteries `
    -DontStopIfGoingOnBatteries

$taskSpecs = @(
    @{ Name = "$TaskPrefix - Monday"; Day = "Monday" },
    @{ Name = "$TaskPrefix - Thursday"; Day = "Thursday" }
)

foreach ($task in $taskSpecs) {
    $trigger = New-ScheduledTaskTrigger -Weekly -DaysOfWeek $task.Day -At $RunAt
    Register-ScheduledTask `
        -TaskName $task.Name `
        -Action $action `
        -Trigger $trigger `
        -Settings $settings `
        -Description "Runs the agentic AI newsletter pipeline." `
        -Force | Out-Null
}

Write-Host "Scheduled tasks created:"
Write-Host "  $TaskPrefix - Monday"
Write-Host "  $TaskPrefix - Thursday"
