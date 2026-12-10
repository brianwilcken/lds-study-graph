# Run on Saturn as the Windows account that owns the Ollama models and WSL distro.
[CmdletBinding(DefaultParameterSetName = 'Ollama')]
param(
    [Parameter(ParameterSetName = 'Ollama')]
    [string]$OllamaPath = (Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'),

    [Parameter(Mandatory, ParameterSetName = 'FastEmbed')]
    [ValidatePattern('^[A-Za-z0-9][A-Za-z0-9._-]*$')]
    [string]$WslDistro,

    [Parameter(Mandatory, ParameterSetName = 'FastEmbed')]
    [ValidatePattern('^/[A-Za-z0-9._/-]+$')]
    [string]$WslRepoPath
)

$ErrorActionPreference = 'Stop'

if ($PSCmdlet.ParameterSetName -eq 'FastEmbed') {
    $taskName = 'Saturn FastEmbed'
    $wsl = Join-Path $env:WINDIR 'System32\wsl.exe'
    $start = 'systemctl start docker && docker compose -f compose.fastembed-saturn.yaml up -d --no-build --wait --wait-timeout 600 && exec sleep infinity'
    $arguments = '--distribution {0} --cd {1} --user root --exec /bin/sh -c "{2}"' -f $WslDistro, $WslRepoPath, $start
    $action = New-ScheduledTaskAction -Execute $wsl -Argument $arguments
} else {
    $taskName = 'Saturn Ollama'
    if (-not $PSBoundParameters.ContainsKey('OllamaPath') -and -not (Test-Path -LiteralPath $OllamaPath)) {
        $OllamaPath = (Get-Command ollama.exe -CommandType Application).Source
    }
    $ollama = (Resolve-Path -LiteralPath $OllamaPath).ProviderPath
    $action = New-ScheduledTaskAction -Execute $ollama -Argument 'serve' -WorkingDirectory (Split-Path -Parent $ollama)
}

$account = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$credential = Get-Credential -UserName $account -Message "Enter the Windows account password for the $taskName boot task."
if (-not $credential) {
    throw 'Boot task registration was cancelled.'
}

$trigger = New-ScheduledTaskTrigger -AtStartup
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -MultipleInstances IgnoreNew -RestartCount 10 -RestartInterval (New-TimeSpan -Minutes 1) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger `
    -Settings $settings -User $credential.UserName -Password ($credential.GetNetworkCredential().Password) `
    -RunLevel Limited -Force | Out-Null

if ($PSCmdlet.ParameterSetName -eq 'Ollama') {
    $userBind = [Environment]::GetEnvironmentVariable('OLLAMA_HOST', 'User')
    $machineBind = [Environment]::GetEnvironmentVariable('OLLAMA_HOST', 'Machine')
    if (-not $userBind -and -not $machineBind) {
        [Environment]::SetEnvironmentVariable('OLLAMA_HOST', '0.0.0.0:11434', 'User')
    }
}

Get-ScheduledTask -TaskName $taskName | Select-Object TaskName, State
