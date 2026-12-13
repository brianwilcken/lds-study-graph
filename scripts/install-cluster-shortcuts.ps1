param(
    [string]$Distribution = 'Ubuntu',
    [string]$LinuxUser = 'bmwin',
    [string]$Repository = '/home/bmwin/lds-study-graph'
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

if ($env:COMPUTERNAME -ine 'Jupiter') {
    throw 'Install the cluster shortcuts on Jupiter.'
}

$desktop = [Environment]::GetFolderPath('DesktopDirectory')
$wsl = Join-Path $env:SystemRoot 'System32\wsl.exe'
$consoleHost = Join-Path $env:SystemRoot 'System32\conhost.exe'
$shell = New-Object -ComObject WScript.Shell
$tools = [ordered]@{
    'Cluster Status' = @{
        File = 'scripts/cluster_status.py'
        Command = 'scripts/cluster_status.py'
        Description = 'View worker and coordinator status on Jupiter'
    }
    'Cluster Workers' = @{
        File = 'scripts/worker_pools.py'
        Command = '-m scripts.worker_pools'
        Description = 'Drain or restore worker assignments on Jupiter'
    }
    'Cluster Shutdown' = @{
        File = 'scripts/shutdown_cluster.py'
        Command = 'scripts/shutdown_cluster.py'
        Description = 'Force shutdown of selected inference peers'
    }
}

foreach ($tool in $tools.Values) {
    & $wsl --distribution $Distribution --user $LinuxUser --cd $Repository --exec /usr/bin/test -r $tool.File
    if ($LASTEXITCODE -ne 0) {
        throw "Cannot read $($tool.File) from the Jupiter checkout at $Repository."
    }
}

foreach ($name in $tools.Keys) {
    $tool = $tools[$name]
    $file = Join-Path $desktop "$name.lnk"
    $shortcut = $shell.CreateShortcut($file)
    # Direct WSL shortcuts on Jupiter fail to launch with quoted distribution or user arguments.
    $shortcut.TargetPath = $consoleHost
    $shortcut.Arguments = "`"$wsl`" --distribution `"$Distribution`" --user `"$LinuxUser`" --cd `"$Repository`" --exec /usr/bin/python3 $($tool.Command)"
    $shortcut.IconLocation = "$wsl,0"
    $shortcut.WorkingDirectory = $env:USERPROFILE
    $shortcut.Description = $tool.Description
    $shortcut.Save()
    Write-Output $file
}
