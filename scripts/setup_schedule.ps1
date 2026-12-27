<#
.SYNOPSIS
Configure, inspect, or remove the Windows Scheduled Task for Learning Journey nightly incremental sync.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File scripts\setup_schedule.ps1 -Time "22:30"
powershell -ExecutionPolicy Bypass -File scripts\setup_schedule.ps1 -Status
powershell -ExecutionPolicy Bypass -File scripts\setup_schedule.ps1 -Uninstall
#>
param(
    [string]$Time = "22:30",
    [string]$TaskName = "LearningJourneyNightlySync",
    [string]$DataDir = "",
    [switch]$Status,
    [switch]$Uninstall,
    [switch]$DryRun
)

$ErrorActionPreference = "Stop"
$RepoRoot = Split-Path -Parent $PSScriptRoot
$SyncScript = Join-Path $RepoRoot "scripts\auto_sync.py"

if ($Status) {
    schtasks /Query /TN $TaskName /FO LIST /V 2>$null
    if ($LASTEXITCODE -ne 0) {
        Write-Output "未找到计划任务：$TaskName（尚未启用每晚自动同步）"
        exit 0
    }
    exit 0
}

if ($Uninstall) {
    if ($DryRun) {
        Write-Output "[DryRun] schtasks /Delete /TN $TaskName /F"
        exit 0
    }
    schtasks /Delete /TN $TaskName /F 2>$null
    if ($LASTEXITCODE -eq 0) {
        Write-Output "已移除每晚自动同步任务：$TaskName（历史学习数据不受影响）"
    } else {
        Write-Output "计划任务 $TaskName 不存在或已移除。"
    }
    exit 0
}

if ($Time -notmatch "^(?:[01]\d|2[0-3]):[0-5]\d$") {
    throw "时间格式错误，应为 24 小时制 HH:MM，例如 22:30"
}

$PythonExe = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $PythonExe) {
    $PythonExe = (Get-Command py -ErrorAction SilentlyContinue).Source
}
if (-not $PythonExe) {
    throw "未找到 Python 3.12，请先安装并加入 PATH"
}

$ArgParts = @("-B", "`"$SyncScript`"")
if ($DataDir) {
    $ArgParts += @("--data", "`"$DataDir`"")
}
$TaskCmd = "`"$PythonExe`" " + ($ArgParts -join " ")

if ($DryRun) {
    Write-Output "[DryRun] TaskName: $TaskName"
    Write-Output "[DryRun] Daily Time: $Time"
    Write-Output "[DryRun] Command: $TaskCmd"
    exit 0
}

schtasks /Create /SC DAILY /ST $Time /TN $TaskName /TR $TaskCmd /F | Out-Null
if ($LASTEXITCODE -ne 0) {
    throw "创建 Windows 计划任务失败，请检查当前用户权限"
}

Write-Output "已启用每晚自动同步计划任务：$TaskName（每天 $Time）"
Write-Output "执行命令：$TaskCmd"
schtasks /Query /TN $TaskName /FO LIST | Select-String -Pattern "TaskName|Next Run Time|Status|任务名|下次运行时间|状态"
