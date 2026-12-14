#Requires -Version 5.1
#Requires -RunAsAdministrator
# The indexer and web service run inside Jupiter's WSL VM. FastEmbed runs on Windows.
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
if ($env:COMPUTERNAME -ne 'Jupiter') { throw 'Run this on Jupiter.' }
$address = '192.168.68.70'
$null = Get-NetIPAddress -AddressFamily IPv4 -IPAddress $address
# Windows sees the coordinator's NAT connection to its own LAN listener as
# originating from the same LAN address, even when WSL's private address changes.
$name = 'LdsCluster-JupiterFastEmbedFromWSL'
$rule = @{
    Name = $name
    Direction = 'Inbound'
    Action = 'Allow'
    Protocol = 'TCP'
    LocalAddress = $address
    LocalPort = 8001
    RemoteAddress = $address
    Profile = 'Any'
    Enabled = 'True'
}
if (Get-NetFirewallRule -Name $name -ErrorAction SilentlyContinue) {
    Set-NetFirewallRule @rule
} else {
    New-NetFirewallRule @rule -DisplayName 'Jupiter FastEmbed from local WSL' | Out-Null
}
Get-NetFirewallRule -Name $name | Get-NetFirewallAddressFilter | Select-Object LocalAddress, RemoteAddress
