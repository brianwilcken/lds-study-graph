#Requires -Version 5.1
#Requires -RunAsAdministrator
# Allow Jupiter to reach the existing LAN-bound OCR container in Saturn's mirrored WSL.
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
if ($env:COMPUTERNAME -ne 'Saturn') { throw 'Run this on Saturn.' }
$address = '192.168.68.68'
$null = Get-NetIPAddress -AddressFamily IPv4 -IPAddress $address
$name = 'Saturn-vLLM-from-Jupiter'
$rule = @{
    Name = $name
    Direction = 'Inbound'
    Action = 'Allow'
    Protocol = 'TCP'
    LocalAddresses = $address
    LocalPorts = 8002
    RemoteAddresses = '192.168.68.70'
    VMCreatorId = '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}'
    Profiles = 'Private'
    Enabled = 'True'
}
if (Get-NetFirewallHyperVRule -Name $name -ErrorAction SilentlyContinue) {
    Set-NetFirewallHyperVRule @rule
} else {
    New-NetFirewallHyperVRule @rule -DisplayName 'Saturn WSL OCR from Jupiter' | Out-Null
}
Get-NetFirewallHyperVRule -Name $name |
    Select-Object Name, Enabled, Direction, Action, Protocol, LocalAddresses, LocalPorts, RemoteAddresses, Profiles
