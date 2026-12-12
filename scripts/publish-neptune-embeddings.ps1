#Requires -RunAsAdministrator

[CmdletBinding()]
param(
    [string]$LanIp = '192.168.68.59',
    [string[]]$ClientIp = @('192.168.68.69')
)

$ErrorActionPreference = 'Stop'
$ports = @(11434, 8001)
$null = Get-NetIPAddress -AddressFamily IPv4 -IPAddress $LanIp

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

# Remove forwards from the earlier loopback deployment so the servers can bind directly.
$oldProxies = netsh.exe interface portproxy show v4tov4
$escapedIp = [regex]::Escape($LanIp)
foreach ($port in $ports) {
    if ($oldProxies -match "^\s*$escapedIp\s+$port\s+127\.0\.0\.1\s+$port\s*$") {
        netsh.exe interface portproxy delete v4tov4 "listenaddress=$LanIp" "listenport=$port"
        if ($LASTEXITCODE -ne 0) { throw "Could not remove the old port $port forward on $LanIp." }
    }
}
