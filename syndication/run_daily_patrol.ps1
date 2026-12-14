param(
    [switch]$DryRun,
    [switch]$RegisterScheduledTask,
    [string]$TaskTime = "10:15"
)

$ErrorActionPreference = "Stop"
$SyndicationDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoRoot = Split-Path -Parent $SyndicationDir
$RuntimeDir = Join-Path $SyndicationDir "runtime"
New-Item -ItemType Directory -Force -Path $RuntimeDir | Out-Null

if ($RegisterScheduledTask) {
    $TaskName = "WenjunBookhouse_FanqieDailyPatrol"
    $ScriptFull = $MyInvocation.MyCommand.Path
    $Action = New-ScheduledTaskAction -Execute "powershell.exe" -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$ScriptFull`""
    $Trigger = New-ScheduledTaskTrigger -Daily -At $TaskTime
    $Settings = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
    Register-ScheduledTask -TaskName $TaskName -Action $Action -Trigger $Trigger -Settings $Settings -Description "文隽书屋完结作品投送番茄作家工作台每日14天滑动窗口自动补仓与健康巡检" -Force | Out-Null
    Write-Host "Registered Windows Scheduled Task '$TaskName' (Daily at $TaskTime, StartWhenAvailable enabled)."
    exit 0
}

$LockFile = Join-Path $RuntimeDir "patrol.lock"
if (Test-Path -LiteralPath $LockFile) {
    $LockAgeMin = ((Get-Date) - (Get-Item -LiteralPath $LockFile).LastWriteTime).TotalMinutes
    if ($LockAgeMin -lt 45) {
        Write-Host "Another patrol instance is active (lock age: $([math]::Round($LockAgeMin, 1)) min). Exiting cleanly."
        exit 0
    }
    Remove-Item -LiteralPath $LockFile -Force -ErrorAction SilentlyContinue
}

Set-Content -LiteralPath $LockFile -Value "$PID $(Get-Date -Format o)" -Encoding UTF8
try {
    $CliPath = Join-Path $SyndicationDir "fanqie_cli.py"
    $LogFile = Join-Path $RuntimeDir "patrol_stdout.log"
    if ((Test-Path -LiteralPath $LogFile) -and ((Get-Item -LiteralPath $LogFile).Length -gt 2MB)) {
        Move-Item -LiteralPath $LogFile -Destination "$LogFile.old" -Force
    }
    $ArgsList = @($CliPath, "patrol")
    if ($DryRun) {
        $ArgsList += "--dry-run"
    }
    $Stamp = Get-Date -Format "yyyy-MM-dd HH:mm:ss"
    Add-Content -LiteralPath $LogFile -Value "=== [$Stamp] Fanqie Patrol Start ===" -Encoding UTF8
    & python @ArgsList 2>&1 | Tee-Object -FilePath $LogFile -Append
    exit $LASTEXITCODE
}
finally {
    Remove-Item -LiteralPath $LockFile -Force -ErrorAction SilentlyContinue
}
