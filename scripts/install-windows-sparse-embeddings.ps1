#Requires -Version 5.1
#Requires -RunAsAdministrator

[CmdletBinding()]
param(
    [Parameter(Mandatory)]
    [ipaddress]$LanIp,
    [ipaddress]$ClientIp = '192.168.68.70',
    [ValidateRange(1, 65535)]
    [int]$Port = 8001,
    [ValidateSet('DmlExecutionProvider', 'CPUExecutionProvider')]
    [string]$Provider = 'DmlExecutionProvider'
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$null = Get-NetIPAddress -AddressFamily IPv4 -IPAddress $LanIp.IPAddressToString
$taskName = "$env:COMPUTERNAME FastEmbed Boot"
$healthUrl = "http://$($LanIp.IPAddressToString):${Port}/health"
$modelName = 'prithivida/Splade_PP_en_v1'
function Set-ClusterFastEmbedAccess {
    $rule = @{
        Name = if ($Port -eq 8001) { 'LdsCluster-FastEmbed' } else { "LdsCluster-FastEmbed-$Port" }
        Direction = 'Inbound'
        Action = 'Allow'
        Enabled = 'True'
        Protocol = 'TCP'
        LocalAddress = $LanIp.IPAddressToString
        LocalPort = $Port
        RemoteAddress = $ClientIp.IPAddressToString
        Profile = 'Any'
    }
    if (Get-NetFirewallRule -Name $rule.Name -ErrorAction SilentlyContinue) {
        Set-NetFirewallRule @rule
    } else {
        New-NetFirewallRule @rule -DisplayName 'Cluster FastEmbed from Jupiter' | Out-Null
    }
}

if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) {
    $health = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 5
    if ($health.models.sparse -ne $modelName -or $health.sparse_provider -ne $Provider) {
        throw "Port $Port is already in use by a different service or execution provider."
    }
    Set-ClusterFastEmbedAccess
    Write-Host 'FastEmbed is already running with the requested provider.'
    return
}

function Invoke-InstallCommand {
    param([string]$Executable, [string[]]$Arguments)
    & $Executable @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$(Split-Path -Leaf $Executable) exited with code $LASTEXITCODE." }
}

$root = Join-Path $env:LOCALAPPDATA 'LdsStudyGraph\FastEmbed'
$null = New-Item -Path $root -ItemType Directory -Force
$uv = Join-Path $root 'uv.exe'
if (-not (Test-Path -LiteralPath $uv)) {
    # https://github.com/astral-sh/uv/releases/tag/0.13.15
    $archive = Join-Path $root 'uv-download.zip'
    try {
        Invoke-WebRequest -UseBasicParsing -Uri 'https://github.com/astral-sh/uv/releases/download/0.13.15/uv-x86_64-pc-windows-msvc.zip' -OutFile $archive
        if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne 'acd56d3aa1f34368c52f7f5d3230abdf3e17f43247c396c0096821f5219b5c6c') {
            throw 'uv download checksum mismatch.'
        }
        Expand-Archive -LiteralPath $archive -DestinationPath $root -Force
    } finally {
        Remove-Item -LiteralPath $archive -ErrorAction SilentlyContinue
    }
}

$env:UV_PYTHON_INSTALL_DIR = Join-Path $root 'managed-python'
$env:UV_LINK_MODE = 'copy'
$venv = Join-Path $root 'venv'
$python = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    Invoke-InstallCommand $uv @('venv', '--python', '3.13', $venv)
}
# Both distributions install into the onnxruntime package directory.
if ($Provider -eq 'CPUExecutionProvider') {
    Invoke-InstallCommand $uv @('pip', 'uninstall', '--python', $python, 'onnxruntime-directml')
}
Invoke-InstallCommand $uv @('pip', 'install', '--python', $python, 'fastembed==0.8.0',
    'onnxruntime==1.24.4', 'numpy==2.4.4', 'tokenizers==0.22.2', 'fastapi==0.135.2', 'uvicorn==0.42.0')
if ($Provider -eq 'DmlExecutionProvider') {
    Invoke-InstallCommand $uv @('pip', 'uninstall', '--python', $python, 'onnxruntime', 'onnxruntime-directml')
    Invoke-InstallCommand $uv @('pip', 'install', '--python', $python, 'onnxruntime-directml==1.24.4')
}

$model = Join-Path $root 'model'
$hf = Join-Path $venv 'Scripts\hf.exe'
Invoke-InstallCommand $hf @('download', 'Qdrant/Splade_PP_en_v1', 'model.onnx', 'config.json',
    'special_tokens_map.json', 'tokenizer.json', 'tokenizer_config.json',
    '--revision', '600ce23fd7611e71694fcf724f46778f1ad24c1c', '--local-dir', $model)
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'serve-neptune-fastembed.py') -Destination $root

Set-ClusterFastEmbedAccess
& (Join-Path $PSScriptRoot 'register-neptune-boot.ps1') -Services FastEmbed -FastEmbedPort $Port -SparseProvider $Provider
Start-ScheduledTask -TaskName $taskName

$deadline = (Get-Date).AddMinutes(2)
do {
    try {
        $health = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 3
        if ($health.models.sparse -eq $modelName -and $health.sparse_provider -eq $Provider) {
            Write-Host "FastEmbed is ready on $LanIp with $Provider."
            return
        }
    } catch {
        # The boot task loads and verifies the model before listening.
    }
    Start-Sleep -Seconds 2
} while ((Get-Date) -lt $deadline)
throw "FastEmbed did not become ready. See $(Join-Path $env:LOCALAPPDATA 'LdsStudyGraph\FastEmbed.err.log')."
