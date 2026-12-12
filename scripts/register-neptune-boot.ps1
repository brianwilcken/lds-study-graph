# Run as the Windows account that owns the Ollama model cache and FastEmbed environment.
[CmdletBinding(DefaultParameterSetName = 'Register')]
param(
    [Parameter(ParameterSetName = 'Register')]
    [int]$FastEmbedPort = 8001,

    [Parameter(ParameterSetName = 'Register')]
    [int]$OllamaPort = 11434,

    [Parameter(ParameterSetName = 'Register')]
    [ValidateSet('FastEmbed', 'Ollama')]
    [string[]]$Services = @('FastEmbed', 'Ollama'),

    [Parameter(Mandatory, ParameterSetName = 'Serve')]
    [ValidateSet('FastEmbed', 'Ollama')]
    [string]$Service,

    [Parameter(Mandatory, ParameterSetName = 'Serve')]
    [int]$Port,

    [ValidateSet('DmlExecutionProvider', 'CPUExecutionProvider')]
    [string]$SparseProvider = 'DmlExecutionProvider',

    [switch]$OllamaCpuOnly,

    [switch]$OllamaVulkanOnly,

    [ValidateSet('0.0.0.0', '127.0.0.1')]
    [string]$ListenAddress = '0.0.0.0'
)

$ErrorActionPreference = 'Stop'
if ($OllamaCpuOnly -and $OllamaVulkanOnly) {
    throw 'Choose either Ollama CPU-only or Vulkan-only mode.'
}
$root = Join-Path $env:LOCALAPPDATA 'LdsStudyGraph'
$fastembed = Join-Path $root 'FastEmbed'
$ollama = Join-Path $env:LOCALAPPDATA 'Programs\Ollama\ollama.exe'
$python = Join-Path $fastembed 'venv\Scripts\python.exe'
$server = Join-Path $fastembed 'serve-neptune-fastembed.py'
$model = Join-Path $fastembed 'model'

if ($PSCmdlet.ParameterSetName -eq 'Serve') {
    # Task Scheduler can stop the launcher without stopping its descendants.
    # A Windows job closes all server processes when the launcher exits.
    Add-Type -TypeDefinition @'
using System;
using System.ComponentModel;
using System.Runtime.InteropServices;

public static class NeptuneServiceJob {
    [StructLayout(LayoutKind.Sequential)]
    private struct BasicLimits {
        public long ProcessTime, JobTime;
        public uint Flags;
        public UIntPtr MinWorkingSet, MaxWorkingSet;
        public uint ActiveProcesses;
        public UIntPtr Affinity;
        public uint Priority, Scheduling;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct ExtendedLimits {
        public BasicLimits Basic;
        public ulong ReadOperations, WriteOperations, OtherOperations;
        public ulong ReadBytes, WriteBytes, OtherBytes;
        public UIntPtr ProcessMemory, JobMemory, PeakProcessMemory, PeakJobMemory;
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern IntPtr CreateJobObject(IntPtr attributes, string name);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool SetInformationJobObject(IntPtr job, int type, ref ExtendedLimits limits, uint size);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);

    [DllImport("kernel32.dll")]
    private static extern IntPtr GetCurrentProcess();

    public static void Attach() {
        IntPtr job = CreateJobObject(IntPtr.Zero, null);
        var limits = new ExtendedLimits();
        limits.Basic.Flags = 0x2000; // JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        const int ExtendedLimitInformation = 9;
        if (job == IntPtr.Zero ||
            !SetInformationJobObject(job, ExtendedLimitInformation, ref limits, (uint)Marshal.SizeOf(limits)) ||
            !AssignProcessToJobObject(job, GetCurrentProcess())) {
            throw new Win32Exception(Marshal.GetLastWin32Error());
        }
        // Windows closes the non-inherited handle when this process exits.
    }
}
'@
    [NeptuneServiceJob]::Attach()

    if ($Service -eq 'FastEmbed') {
        $executable = $python
        # The original DirectML server already defaults to this provider.
        $arguments = '"{0}" --model-dir "{1}" --host {2} --port {3}' -f
            $server, $model, $ListenAddress, $Port
        if ($SparseProvider -ne 'DmlExecutionProvider') {
            $arguments += " --provider $SparseProvider"
        }
        $workingDirectory = $fastembed
    } else {
        $executable = $ollama
        $arguments = 'serve'
        $workingDirectory = Split-Path -Parent $ollama
        $env:OLLAMA_HOST = "${ListenAddress}:$Port"
        if ($OllamaCpuOnly -or $OllamaVulkanOnly) {
            $env:CUDA_VISIBLE_DEVICES = '-1'
            $env:HIP_VISIBLE_DEVICES = '-1'
        }
        if ($OllamaCpuOnly) {
            $env:OLLAMA_VULKAN = '0'
        } else {
            $env:OLLAMA_VULKAN = '1'
        }
        if (-not $env:OLLAMA_MODELS) {
            $env:OLLAMA_MODELS = Join-Path $env:USERPROFILE '.ollama\models'
        }
        if ($Port -ne 11434) {
            $env:OLLAMA_NOPRUNE = '1'
        }
    }

    Start-Process -FilePath $executable -ArgumentList $arguments -NoNewWindow -Wait `
        -WorkingDirectory $workingDirectory `
        -RedirectStandardOutput (Join-Path $root "$Service.out.log") `
        -RedirectStandardError (Join-Path $root "$Service.err.log")
    # A serving process should keep running. Let Task Scheduler restart it if it exits.
    exit 1
}

$requiredFiles = @()
if ($Services -contains 'Ollama') { $requiredFiles += $ollama }
if ($Services -contains 'FastEmbed') { $requiredFiles += $python, $server, (Join-Path $model 'model.onnx') }
foreach ($path in $requiredFiles) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "Required service file is missing at $path."
    }
}

$launcher = Join-Path $root 'register-neptune-boot.ps1'
if ($PSCommandPath -ne $launcher) {
    Copy-Item -LiteralPath $PSCommandPath -Destination $launcher
}
$account = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$principal = New-ScheduledTaskPrincipal -UserId $account -LogonType S4U -RunLevel Limited
$trigger = New-ScheduledTaskTrigger -AtStartup
$trigger.Delay = 'PT20S'
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) `
    -MultipleInstances IgnoreNew -StartWhenAvailable -RestartCount 10 -RestartInterval (New-TimeSpan -Minutes 1) `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$powershell = Join-Path $PSHOME 'powershell.exe'

$ports = @{ FastEmbed = $FastEmbedPort; Ollama = $OllamaPort }
foreach ($name in $Services) {
    $arguments = '-NoProfile -NonInteractive -ExecutionPolicy RemoteSigned -File "{0}" -Service {1} -Port {2} -ListenAddress {3} -SparseProvider {4}' -f
        $launcher, $name, $ports[$name], $ListenAddress, $SparseProvider
    if ($name -eq 'Ollama' -and $OllamaCpuOnly) { $arguments += ' -OllamaCpuOnly' }
    if ($name -eq 'Ollama' -and $OllamaVulkanOnly) { $arguments += ' -OllamaVulkanOnly' }
    $action = New-ScheduledTaskAction -Execute $powershell -Argument $arguments -WorkingDirectory $root
    Register-ScheduledTask -TaskName "$env:COMPUTERNAME $name Boot" -Action $action -Trigger $trigger `
        -Principal $principal -Settings $settings -Force | Out-Null
}

Get-ScheduledTask -TaskName @($Services | ForEach-Object { "$env:COMPUTERNAME $_ Boot" }) |
    Select-Object TaskName, State
