# Serve embeddings with FastEmbed and Ollama

[Documentation](../README.md#operations)

Start the local SPLADE++ service with Docker Compose. The first start
downloads the model into the `fastembed-cache` volume.

```bash
docker compose up -d --wait fastembed
```

The endpoint accepts a batch of texts and returns sparse `indices` and
`values` in `data`. Set `input_type` to `passage` when indexing and `query`
when searching. Ollama serves BGE-M3 for dense embeddings. [SPLADE guide](https://qdrant.tech/documentation/fastembed/fastembed-splade/)

```bash
curl --fail-with-body -sS http://127.0.0.1:8001/v1/sparse-embeddings \
  -H 'Content-Type: application/json' \
  -d '{"input":["general conference and scripture study"],"input_type":"query"}'
```

## Serve embeddings on NEPTUNE

NEPTUNE runs both embedding services in Windows on its Radeon RX 560.
Ollama uses Vulkan for BGE-M3. FastEmbed uses DirectML for SPLADE++ and
checks that its startup inference actually executes a DirectML operator.
Its health response reports `DmlExecutionProvider`.
[ONNX Runtime DirectML](https://onnxruntime.ai/docs/execution-providers/DirectML-ExecutionProvider.html)

To rebuild the FastEmbed environment, run these commands from a Windows
checkout with `uv` on PATH. The service uses a local copy of the same model
snapshot as the CPU container. [Hugging Face CLI](https://huggingface.co/docs/huggingface_hub/guides/cli)

```powershell
$root = Join-Path $env:LOCALAPPDATA 'LdsStudyGraph\FastEmbed'
$env:UV_PYTHON_INSTALL_DIR = Join-Path $root 'managed-python'
$venv = Join-Path $root 'venv'
$python = Join-Path $venv 'Scripts\python.exe'
uv venv --python 3.13 $venv
uv pip install --python $python fastembed==0.8.0 onnxruntime==1.24.4 numpy==2.4.4 tokenizers==0.22.2 fastapi==0.135.2 uvicorn==0.42.0
uv pip uninstall --python $python onnxruntime
uv pip install --python $python onnxruntime-directml==1.24.4
& (Join-Path $venv 'Scripts\hf.exe') download Qdrant/Splade_PP_en_v1 `
  model.onnx config.json special_tokens_map.json tokenizer.json tokenizer_config.json `
  --revision 600ce23fd7611e71694fcf724f46778f1ad24c1c --local-dir (Join-Path $root 'model')
Copy-Item .\scripts\serve-neptune-fastembed.py $root
```

Use the Windows account that owns the Ollama model cache. From Administrator
PowerShell, run [`scripts/register-neptune-boot.ps1`](../../scripts/register-neptune-boot.ps1)
to register the `NEPTUNE FastEmbed Boot` and `NEPTUNE Ollama Boot` tasks.
They start in Session 0 at boot with S4U and retry if a server exits.
Task logs are under `%LOCALAPPDATA%\LdsStudyGraph`. The old Ollama Startup
shortcut is backed up there and the former WSL FastEmbed logon task is
disabled. [Windows Task Scheduler logon types](https://learn.microsoft.com/en-us/openspecs/windows_protocols/ms-tsch/6daca1c9-6766-46f4-9378-5f5a9260c967)

From Administrator PowerShell, run
[`scripts/publish-neptune-embeddings.ps1`](../../scripts/publish-neptune-embeddings.ps1).
Both boot tasks listen directly on IPv4, including loopback. The script
allows Jupiter (`192.168.68.70`) to reach NEPTUNE's LAN ports 11434 and 8001
through the Private firewall profile and removes the old forwards. Direct
listeners also accept traffic once Wi-Fi obtains its address at boot.
If the cluster addresses change, pass `-LanIp` and `-ClientIp` to update
the firewall rule and update the client URLs.
[Windows Firewall rules](https://learn.microsoft.com/en-us/windows/security/operating-system-security/network-security/windows-firewall/configure-with-command-line)

```powershell
Start-ScheduledTask -TaskName 'NEPTUNE Ollama Boot'
Start-ScheduledTask -TaskName 'NEPTUNE FastEmbed Boot'
ollama pull bge-m3:latest
curl.exe -fsS http://127.0.0.1:11434/api/tags
curl.exe -fsS http://127.0.0.1:8001/health
```

Ollama's runner uses an app-local `vulkan-1.dll` beside `llama-server.exe`
under `%LOCALAPPDATA%\Programs\Ollama\lib\ollama`. On this host, the
loader is a copy of the signed Windows driver file
`%SystemRoot%\System32\vulkan-1-999-0-0-0.dll`. After an Ollama update,
send a dense embedding request and check that `ollama ps` reports
`100% GPU` for `bge-m3:latest`. If the update removed the local loader
and the runner falls back to CPU, restore the verified copy and reload
the model. [Ollama Vulkan support](https://docs.ollama.com/gpu#vulkan-gpu-support)

The AMD utilities `clinfo.exe` and `AMDRSServ.exe` require `OpenCL.dll`.
NEPTUNE's AMD OpenCL driver package maps its signed `AMD_OpenCL64.dll` to
`System32\OpenCL.dll` and `AMD_OpenCL32.dll` to `SysWOW64\OpenCL.dll`.
Use the installed driver package to restore these files if Windows reports
them missing after servicing.

From Jupiter, verify both URLs and compare the BGE-M3 digest from `/api/tags`
against `result.config.metadata.dense_model_digest` from the existing Qdrant
collection before switching it over. The indexer and study UI each enforce
the digest match.

```bash
curl -fsS --connect-timeout 5 http://192.168.68.59:11434/api/tags
curl -fsS --connect-timeout 5 http://192.168.68.59:8001/health
curl -fsS --connect-timeout 5 http://127.0.0.1:6333/collections/lds_passages
```

For an existing study UI checkout, set
`LDS_STUDY_OLLAMA_URL=http://192.168.68.59:11434` and
`LDS_STUDY_FASTEMBED_URL=http://192.168.68.59:8001` in its launch environment.

## Run FastEmbed on Saturn

Saturn joins Neptune and Callisto for dense BGE-M3 and sparse SPLADE++
embeddings. Keep Ollama running for BGE-M3. After a query or import uses
Saturn, check the loaded models with
`curl -fsS http://192.168.68.68:11434/api/ps`. The scheduler excludes these
hosts from LLM work even if they have Gemma installed.

Saturn uses the native Windows DirectML service for SPLADE++. Run this from the
checkout in Administrator PowerShell under the account that owns the model cache.
The installer registers the `SATURN FastEmbed Boot` task and allows Jupiter to
reach port `8001`.

```powershell
.\scripts\install-windows-sparse-embeddings.ps1 -LanIp 192.168.68.68
```

From Jupiter, check that the endpoint reports `DmlExecutionProvider`.

```bash
curl -fsS --connect-timeout 5 http://192.168.68.68:8001/health
```

## Optional CUDA container on Saturn

Use this procedure when selecting the CUDA container as an alternative to
DirectML. Disable and stop the `SATURN FastEmbed Boot` task before starting a
container on port `8001`.

Copy `compose.fastembed-saturn.yaml` to Saturn. It builds a CUDA-enabled
FastEmbed image and requests one NVIDIA GPU. Docker Desktop needs its WSL 2
backend and an NVIDIA driver with CUDA support. From the folder containing
the file, run the firewall command in Administrator PowerShell and start
the service. [Docker Desktop GPU setup](https://docs.docker.com/desktop/features/gpu/)

```powershell
New-NetFirewallRule -Name 'FastEmbed-from-Jupiter' -DisplayName 'FastEmbed from Jupiter' `
  -Direction Inbound -Action Allow -Protocol TCP -LocalPort 8001 `
  -LocalAddress 192.168.68.68 -RemoteAddress 192.168.68.70
docker compose -f .\compose.fastembed-saturn.yaml up -d --build --wait --wait-timeout 600
```

If Saturn's LAN address changes, set `$env:SATURN_LAN_IP` to the new address
before running Compose. For an existing deployment, update the firewall rule
in Administrator PowerShell and recreate the container using the existing image.
The named volume retains the downloaded model.

```powershell
Set-NetFirewallRule -Name 'FastEmbed-from-Jupiter' -LocalAddress 192.168.68.68
docker compose -f .\compose.fastembed-saturn.yaml up -d --force-recreate --wait --wait-timeout 600
docker compose -f .\compose.fastembed-saturn.yaml ps
```

Use the same LAN address for the firewall rule and the requests from Jupiter.
`docker compose ps` should show `192.168.68.68:8001->8000/tcp` with the default address.

From Jupiter, confirm the health response shows `CUDAExecutionProvider` in
`sparse_provider` and test an embedding request.

```bash
curl -fsS --connect-timeout 5 http://192.168.68.68:8001/health
curl -fsS --connect-timeout 5 http://192.168.68.68:8001/v1/sparse-embeddings \
  -H 'Content-Type: application/json' \
  -d '{"input":["general conference and scripture study"],"input_type":"passage"}'
```

After the test passes, stop the existing indexer on Jupiter and rerun it with
`--fastembed-url http://192.168.68.68:8001`. The indexer reuses the existing
Qdrant collection and its completed points.

## Start Saturn's Ollama before Windows sign-in

Copy `scripts/register-saturn-startup.ps1` to a local Windows folder on Saturn.
Run it in Administrator PowerShell under the Windows account that installed
Ollama and registered the `Ubuntu` WSL distro. Enter that account's password
in the credential prompt.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\register-saturn-startup.ps1
```

The `Saturn Ollama` task runs `ollama serve` at system startup using that
account's model directory and environment. Use `-OllamaPath` if the executable
is outside the standard user installation directory. Disable Ollama's sign-in
startup entry in Windows **Settings → Apps → Startup** so the boot task owns
the server. [Ollama environment settings](https://docs.ollama.com/faq#setting-environment-variables-on-windows)

## Optional CUDA container startup before Windows sign-in

Docker Desktop starts at sign-in. To run FastEmbed at boot, move the Compose
project to Docker Engine inside Saturn's `Ubuntu` WSL 2 distro. In Saturn
PowerShell, save the existing FastEmbed image while Docker Desktop is running.
[Docker Desktop startup settings](https://docs.docker.com/desktop/settings-and-maintenance/settings/)

```powershell
docker image save --output "$env:USERPROFILE\saturn-fastembed.tar" saturn-fastembed-fastembed
```

In Docker Desktop, disable WSL integration for the Ubuntu distro and disable
the start-at-sign-in setting. Release port 8001 by stopping the Desktop
container from Windows PowerShell, then quit Docker Desktop from the tray.

```powershell
docker.exe --context desktop-linux stop saturn-fastembed-fastembed-1
```

In Ubuntu, add
`systemd=true` under `[boot]` in `/etc/wsl.conf`. On Saturn, add
`networkingMode=mirrored` under `[wsl2]` in
`%USERPROFILE%\.wslconfig` so Ubuntu can publish on Saturn's LAN address.
Merge the entries into any existing sections. Run `wsl.exe --shutdown` from
PowerShell, then reopen Ubuntu. [WSL systemd](https://learn.microsoft.com/windows/wsl/systemd) · [WSL mirrored networking](https://learn.microsoft.com/windows/wsl/networking#mirrored-mode-networking)

Inside Ubuntu, install Docker Engine with its Compose plugin from Docker's
Ubuntu repository. Install the NVIDIA Container Toolkit and configure it
for Docker. Then load the exported image and start FastEmbed from the
repository. The new engine creates its model cache during the first startup.
[Docker Engine installation](https://docs.docker.com/engine/install/ubuntu/) · [NVIDIA Container Toolkit installation](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html)

```bash
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker
sudo docker info --format '{{.OperatingSystem}}'
```

Confirm the engine reports Ubuntu before loading the image. If the socket
is missing, run `sudo systemctl start docker`. If the daemon is already
active and the socket path is still missing, run
`sudo systemctl restart docker.socket docker.service` to recreate it.
A missing `docker.service` means the Ubuntu Docker Engine still needs to be
installed.

```bash
sudo docker image inspect saturn-fastembed-fastembed:latest >/dev/null 2>&1 ||
  sudo docker load -i /mnt/c/Users/bmwin/saturn-fastembed.tar
cd ~/lds-conference-scraper
sudo docker compose -f compose.fastembed-saturn.yaml up -d --no-build --wait --wait-timeout 600
```

From Jupiter, check `http://192.168.68.68:8001/health`. If Ubuntu reports the
container healthy and Jupiter cannot connect, allow Jupiter through the WSL
Hyper-V firewall in Administrator PowerShell.
[Hyper-V firewall rules](https://learn.microsoft.com/windows/security/operating-system-security/network-security/windows-firewall/hyper-v-firewall)

```powershell
New-NetFirewallHyperVRule -Name 'Saturn-FastEmbed-from-Jupiter' -DisplayName 'Saturn FastEmbed from Jupiter' `
  -VMCreatorId '{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}' -Direction Inbound -Action Allow `
  -Protocol TCP -LocalPorts 8001 -LocalAddresses 192.168.68.68 -RemoteAddresses 192.168.68.70
```

Register the boot task from Administrator PowerShell. Use the Ubuntu path
printed by `pwd` in the repository as `-WslRepoPath`.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File .\register-saturn-startup.ps1 `
  -WslDistro Ubuntu -WslRepoPath /home/bmwin/lds-conference-scraper
```

The `Saturn FastEmbed` task keeps WSL running after Compose reports the
container healthy. Test both ports from Jupiter after reboot while Saturn is
still at the Windows sign-in screen. FastEmbed's health response should
report `CUDAExecutionProvider`.

```bash
curl -fsS --connect-timeout 5 http://192.168.68.68:11434/api/tags
curl -fsS --connect-timeout 5 http://192.168.68.68:8001/health
```
