<#
.SYNOPSIS
    一键建立到 gpu04 多租户演示原型的 SSH 加密隧道（Windows PowerShell 5.1+）。

.EXAMPLE
    # 默认仅建立隧道并检查远端健康（推荐投屏使用，不打印口令）
    powershell -ExecutionPolicy Bypass -File demo/scripts/connect_demo.ps1

.EXAMPLE
    # 建立隧道并静默复制演示口令到剪贴板（不显示在屏幕）
    powershell -ExecutionPolicy Bypass -File demo/scripts/connect_demo.ps1 -CopyKey

.EXAMPLE
    # 本机 18090 端口被占用时切换本地端口，并在终端显示口令
    powershell -ExecutionPolicy Bypass -File demo/scripts/connect_demo.ps1 -LocalPort 18091 -ShowKey
#>
[CmdletBinding()]
param(
    [int]$LocalPort = 18090,
    [int]$RemotePort = 18090,
    [string]$HostAlias = "gpu04",
    [string]$JumpTarget = "jiguoding@114.212.10.38",
    [string]$RemoteTarget = "jgd@10.0.0.15",
    [string]$RemoteDemoDir = "/data1/jgd/tenant-platform-demo",
    [switch]$CopyKey,
    [switch]$ShowKey
)

$ErrorActionPreference = "Stop"

# 判断本机 ~/.ssh/config 是否已配置 HostAlias（无配置时自动走 ProxyJump）
$sshConfig = Join-Path $env:USERPROFILE ".ssh\config"
$hasAlias = $false
if (Test-Path $sshConfig) {
    $pattern = "^\s*Host\s+.*\b" + [regex]::Escape($HostAlias) + "\b"
    if (Select-String -Path $sshConfig -Pattern $pattern -Quiet) {
        $hasAlias = $true
    }
}

$sshArgs = @("-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=3")
if ($hasAlias) {
    $sshTarget = @($HostAlias)
    Write-Host "[connect] 使用本地 SSH 别名: $HostAlias" -ForegroundColor Cyan
} else {
    $sshTarget = @("-J", $JumpTarget, $RemoteTarget)
    Write-Host "[connect] 未检测到 SSH 别名 $HostAlias，改用跳板机直连: $JumpTarget -> $RemoteTarget" -ForegroundColor Cyan
}

# 1. 检查远端演示服务健康；若未启动则自动拉起
Write-Host "[connect] 检查 gpu04 演示服务健康状态..." -ForegroundColor Cyan
$healthOut = & ssh @sshArgs @sshTarget "bash $RemoteDemoDir/scripts/democtl.sh health" 2>$null
if ($LASTEXITCODE -ne 0 -or -not ($healthOut -match '"ok"\s*:\s*true')) {
    Write-Host "[connect] 远端服务未就绪，正在尝试启动..." -ForegroundColor Yellow
    & ssh @sshArgs @sshTarget "bash $RemoteDemoDir/scripts/democtl.sh start"
    if ($LASTEXITCODE -ne 0) {
        throw "远端服务启动失败，请确认 gpu04 SSH 登录凭据与服务目录正常。"
    }
}

# 2. 按需获取演示口令（默认不打印，避免投屏泄露）
if ($CopyKey -or $ShowKey) {
    $keyVal = (& ssh @sshArgs @sshTarget "cat $RemoteDemoDir/run/demo_access.key" | Out-String).Trim()
    if (-not $keyVal) {
        Write-Warning "未能读取演示口令文件 $RemoteDemoDir/run/demo_access.key"
    } else {
        if ($CopyKey) {
            Set-Clipboard -Value $keyVal
            Write-Host "[connect] 演示口令已静默复制到剪贴板（未打印在终端）。" -ForegroundColor Green
        }
        if ($ShowKey) {
            Write-Host "[connect] 演示口令: $keyVal" -ForegroundColor Yellow
        }
    }
} else {
    Write-Host "[connect] 提示：加 -CopyKey 可静默复制口令到剪贴板，加 -ShowKey 可在终端显示口令。" -ForegroundColor DarkGray
}

# 3. 建立前台 SSH 加密隧道（保持窗口开启即可访问，Ctrl+C 关闭）
$url = "http://127.0.0.1:$LocalPort/admin/"
Write-Host ""
Write-Host "==========================================================" -ForegroundColor Green
Write-Host "  隧道建立中，请在浏览器打开: $url" -ForegroundColor Green
Write-Host "  保持本窗口开启；演示完毕按 Ctrl+C 即可关闭隧道。" -ForegroundColor Green
Write-Host "==========================================================" -ForegroundColor Green
Write-Host ""

& ssh -N -o ExitOnForwardFailure=yes @sshArgs -L "127.0.0.1:${LocalPort}:127.0.0.1:${RemotePort}" @sshTarget
