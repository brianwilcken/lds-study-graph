#Requires -Version 5.1
#Requires -RunAsAdministrator

[CmdletBinding()]
param(
    [ipaddress]$CoordinatorAddress = '192.168.68.70',
    [ValidatePattern('\Assh-ed25519 [A-Za-z0-9+/]+={0,2}(?: [^\r\n]*)?\z')]
    [Parameter(Mandatory)]
    [string]$CoordinatorPublicKey,
    [switch]$AllowPreviewFallback
)

$ErrorActionPreference = 'Stop'

function Install-OpenSshPreview {
    if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') {
        throw 'The pinned OpenSSH Preview installer requires x64 Windows PowerShell.'
    }

    # https://github.com/PowerShell/Win32-OpenSSH/releases/tag/10.4.0.0p1-Preview
    $url = 'https://github.com/PowerShell/Win32-OpenSSH/releases/download/10.4.0.0p1-Preview/OpenSSH-Win64-v10.4.0.0.msi'
    $expectedHash = '788d8643464a01eb63640a2fd746f9ed23d106b5a901a35f88dc8cd40e446ac9'
    $msi = Join-Path $env:TEMP ("cluster-openssh-{0}.msi" -f [guid]::NewGuid())
    try {
        Write-Host 'Installing the checksum-pinned Win32-OpenSSH Preview server.'
        Invoke-WebRequest -UseBasicParsing -Uri $url -OutFile $msi
        if ((Get-FileHash -LiteralPath $msi -Algorithm SHA256).Hash -ne $expectedHash) {
            throw 'OpenSSH installer checksum mismatch.'
        }
        $arguments = @('/i', ('"{0}"' -f $msi), 'ADDLOCAL=Server', '/quiet', '/norestart')
        $installer = Start-Process msiexec.exe -ArgumentList $arguments -Wait -PassThru
        if ($installer.ExitCode -eq 3010) {
            throw 'The installer requires a reboot. Rerun this script after restarting Windows.'
        }
        if ($installer.ExitCode -ne 0) {
            throw "OpenSSH installer exited with code $($installer.ExitCode)."
        }
    } finally {
        Remove-Item -LiteralPath $msi -ErrorAction SilentlyContinue
    }
}

if (-not (Get-Service -Name sshd -ErrorAction SilentlyContinue)) {
    $capability = $null
    try {
        Write-Host 'Installing the built-in Windows OpenSSH Server feature.'
        $capability = Add-WindowsCapability -Online -Name 'OpenSSH.Server~~~~0.0.1.0'
    } catch {
        if (-not $AllowPreviewFallback) {
            throw "The Windows OpenSSH feature install failed. Retry with -AllowPreviewFallback to permit the x64 Preview installer. $($_.Exception.Message)"
        }
        Install-OpenSshPreview
    }
    if ($capability.RestartNeeded) {
        throw 'Windows requires a reboot to finish installing OpenSSH. Rerun this script after restarting Windows.'
    }
}

$service = Get-Service -Name sshd
$coordinator = $CoordinatorAddress.IPAddressToString
$rule = @{
    Name = 'LdsClusterSshFromJupiter'
    Direction = 'Inbound'
    Action = 'Allow'
    Enabled = 'True'
    Profile = 'Any'
    Protocol = 'TCP'
    LocalPort = 22
    RemoteAddress = $coordinator
}
if (Get-NetFirewallRule -Name $rule.Name -ErrorAction SilentlyContinue) {
    Set-NetFirewallRule @rule
} else {
    New-NetFirewallRule @rule -DisplayName 'SSH from Jupiter' | Out-Null
}
if ($installing) {
    # Scope the allow rule created by the installer. Preserve existing administrator rules.
    Get-NetFirewallRule -Name 'OpenSSH-Server-In-TCP','sshd' -ErrorAction SilentlyContinue |
        Where-Object { $_.Direction -eq 'Inbound' -and $_.Action -eq 'Allow' } |
        Set-NetFirewallRule -RemoteAddress $coordinator
}

Set-Service -Name sshd -StartupType Automatic
if ($service.Status -ne 'Running') { Start-Service -Name sshd }

$sshDirectory = Join-Path $env:ProgramData 'ssh'
$keyFile = Join-Path $sshDirectory 'administrators_authorized_keys'
$existing = ''
if (Test-Path -LiteralPath $keyFile) {
    $existing = [IO.File]::ReadAllText($keyFile)
}
$keyFields = ($CoordinatorPublicKey -split ' ', 3)[0..1] -join ' '
$keyPattern = '(?:^|\s)' + [regex]::Escape($keyFields) + '(?:\s|$)'
if ($existing -cnotmatch $keyPattern) {
    $prefix = if ($existing.Length -gt 0 -and -not $existing.EndsWith("`n")) { "`r`n" } else { '' }
    Add-Content -LiteralPath $keyFile -Encoding ascii -Value ($prefix + $CoordinatorPublicKey)
}
icacls.exe $keyFile /inheritance:r /grant:r '*S-1-5-32-544:F' '*S-1-5-18:F'
if ($LASTEXITCODE -ne 0) { throw 'Could not set the administrator SSH key file permissions.' }

Get-NetTCPConnection -LocalPort 22 -State Listen | Format-Table LocalAddress,LocalPort,OwningProcess
Write-Host "SSH is listening on $env:COMPUTERNAME. The configured SSH firewall rules allow $coordinator."

$keygen = Get-Command ssh-keygen.exe -CommandType Application -ErrorAction SilentlyContinue |
    Select-Object -First 1 -ExpandProperty Source
if (-not $keygen) {
    $keygen = @("$env:WINDIR\System32\OpenSSH\ssh-keygen.exe",
        "$env:ProgramFiles\OpenSSH\ssh-keygen.exe",
        "$env:ProgramFiles\OpenSSH-Win64\ssh-keygen.exe") |
        Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
}
if (-not $keygen) { throw 'SSH is configured, but ssh-keygen.exe was unavailable to display the host fingerprint.' }
Write-Host 'Compare this Ed25519 host fingerprint on the first connection from Jupiter.'
& $keygen -lf (Join-Path $sshDirectory 'ssh_host_ed25519_key.pub')
if ($LASTEXITCODE -ne 0) { throw 'Could not read the Ed25519 host fingerprint.' }
