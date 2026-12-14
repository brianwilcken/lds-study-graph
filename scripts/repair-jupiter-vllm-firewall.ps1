# Historical Ceres-to-Jupiter deployment only. The current coordinator uses a local tunnel.
# Keep Docker's explicit block on every TCP port except the scoped vLLM port.
# UDP and Hyper-V rules are unchanged.
#Requires -RunAsAdministrator
$ErrorActionPreference = 'Stop'
if ($env:COMPUTERNAME -ne 'Jupiter') { throw 'Run this only on Jupiter.' }
$blockName = 'TCP Query User{2347FCDF-BF3B-405C-A0D9-71BBC0BAB104}C:\users\bmwin\appdata\local\programs\dockerdesktop\resources\com.docker.backend.exe'
$allowName = 'Jupiter-vLLM-8002-from-Ceres'
$block = Get-NetFirewallRule -Name $blockName
if ($block.Action -ne 'Block' -or $block.Direction -ne 'Inbound') {
    throw 'The diagnosed Docker block rule has changed; inspect before proceeding.'
}
# Restrict the existing exception before removing the conflicting port block.
Set-NetFirewallRule -Name $allowName -Enabled True -Direction Inbound -Action Allow `
    -Profile Private -Protocol TCP -LocalAddress 192.168.68.70 `
    -LocalPort 8002 -RemoteAddress 192.168.68.69
Set-NetFirewallRule -Name $blockName -Protocol TCP -LocalPort '1-8001','8003-65535'
Get-NetFirewallRule -Name $allowName,$blockName |
    Format-List Name,Enabled,Direction,Action,Profile
Get-NetFirewallRule -Name $allowName,$blockName | Get-NetFirewallPortFilter |
    Format-List Protocol,LocalPort
# Roll back the TCP block, if needed:
# Set-NetFirewallRule -Name $blockName -Protocol TCP -LocalPort Any
# The former allow rule used Profile Any; keep Private unless explicitly needed.
