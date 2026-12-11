#Requires -RunAsAdministrator

[CmdletBinding()]
param(
    [string]$LanIp = '192.168.68.59',
    [string[]]$ClientIp = @('192.168.68.69')
)

$ErrorActionPreference = 'Stop'
$ports = @(11434, 8001)
$null = Get-NetIPAddress -AddressFamily IPv4 -IPAddress $LanIp

# Windows reaches both Ollama and the WSL-forwarded FastEmbed over loopback.
foreach ($port in $ports) {
    netsh.exe interface portproxy add v4tov4 "listenaddress=$LanIp" "listenport=$port" `
        connectaddress=127.0.0.1 "connectport=$port"
    if ($LASTEXITCODE -ne 0) { throw "Could not publish port $port on $LanIp." }
}

$rule = @{
    Name = 'NEPTUNE-Embeddings'
    Direction = 'Inbound'
    Action = 'Allow'
    Enabled = 'True'
    Protocol = 'TCP'
    LocalAddress = $LanIp
    LocalPort = $ports
    RemoteAddress = $ClientIp
    Profile = 'Private'
}
if (Get-NetFirewallRule -Name $rule.Name -ErrorAction SilentlyContinue) {
    Set-NetFirewallRule @rule
} else {
    New-NetFirewallRule @rule -DisplayName 'NEPTUNE embeddings from cluster clients' | Out-Null
}

netsh.exe interface portproxy show v4tov4
