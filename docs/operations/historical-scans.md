# Transcribe historical conference scans with Docling

[Documentation](../README.md#operations)

The scan manifest is
`data/retrieval/sources/additional-church/conference-reports/scan-downloads.json`.
It records the archived PDF, checksum, and page-image archive when available.
The transcription command defaults to Granite Docling V2 500M and supports
Granite Docling V2 2B via `--preset granite_docling_v2_2b`. Both read the
PDF page images.
[Docling VLM pipeline](https://docling-project.github.io/docling/usage/model_catalog/)

Install Docling in an isolated CPU environment. Run these commands from the
repository root.

```bash
python3 -m venv --without-pip data/retrieval/docling-venv
.venv/bin/python -m pip --python data/retrieval/docling-venv/bin/python install \
  --index-url https://download.pytorch.org/whl/cpu torch torchvision
.venv/bin/python -m pip --python data/retrieval/docling-venv/bin/python install \
  docling 'transformers>=5.23'
```

Run one page first. The first conversion downloads model weights into the
cache below. The output directory contains Markdown, Docling JSON with page
provenance, and a record of the scanned source and model.

```bash
HF_HOME="$PWD/data/retrieval/docling-cache" \
  data/retrieval/docling-venv/bin/python -m scraper.transcribe_conference_reports \
  --report conferencereport1880a --pages 7 7
```

Omit `--pages` to process a whole report or omit both filters to process all
reports in the manifest. The command reuses successfully saved conversions
that match the scan and model configuration. Transcriptions are staged under
`conference-reports/docling/` for review before corpus ingestion.

For a GPU run, copy the scan manifest and its `scans/` directory together
to the GPU host. Install a CUDA build of PyTorch in the Docling environment
there. Pass `--device cuda` to require GPU inference and use `--manifest` if
you stored the scans outside the default repository path.
[PyTorch installation](https://pytorch.org/get-started/locally/)

Run a 2B pilot on a GPU host from the repository root. Install Docling with
V2 preset support and Transformers 5.23 or newer in the GPU environment.
The first run downloads the 2B weights. The separate output directory keeps
both models' transcriptions available for comparison.
[Granite Docling V2 2B model card](https://huggingface.co/ibm-granite/granite-docling-v2-2b)

```bash
HF_HOME="$PWD/data/retrieval/docling-cache" \
  data/retrieval/docling-venv/bin/python -m scraper.transcribe_conference_reports \
  --device cuda --preset granite_docling_v2_2b \
  --report conferencereport1897sa --pages 5 5 \
  --output-dir data/retrieval/docling-pilot-2b
```

## Run the historical vision queue on multiple GPUs

The coordinator keeps the queue and completed transcriptions in SQLite. The
workers read local copies of the scans and use Granite Docling V2 2B through
either local CUDA or a vLLM endpoint. Use a persistent host for the coordinator.
Workers can join while a queue is running.

### Monitoring the Jupiter vision queue

For a standalone backfill, Jupiter can run the coordinator at
`http://127.0.0.1:8078` and the worker processes locally. The following
addresses assume manually started LAN services. The import controller uses
[on-demand workers](pipelines.md#verify-jupiters-worker-connections) instead. Each worker sends page images to its assigned GPU host.

| Worker | vLLM endpoint |
| --- | --- |
| `jupiter` | `http://192.168.68.70:8002` |
| `saturn` | `http://192.168.68.68:8002` |
| `venus` | `http://192.168.68.57:8002` |

```bash
.venv/bin/python -m scraper.conference_vision_queue status
tail -F data/retrieval/vision-run/{coordinator,jupiter,saturn,venus}.log
```

Completed ranges live in SQLite. The export command below writes their
Markdown, Docling JSON, and provenance to `data/retrieval/vision-transcriptions/`.
For Jupiter's LAN binding and deployment checks, see [the Jupiter vLLM runbook](jupiter-vllm.md).

### Initialize and run the queue

The staged queue is `data/retrieval/sources/additional-church/conference-reports/vision-queue.sqlite3`.
To create it from the manifest, run the initialization command in the Docling
environment. It verifies the scan checksums and creates eight-page ranges.
An identical initialization preserves completed ranges.

```bash
data/retrieval/docling-venv/bin/python -m scraper.conference_vision_queue init
.venv/bin/python -m scraper.conference_vision_queue status
```

For a pilot, use a separate database and add `--report conferencereport1897sa
--pages 5 5` to `init`. Put `--db data/retrieval/docling-pilot.sqlite3`
before the subcommand on each coordinator command for that pilot.

On the coordinator, create a token file once and copy it to each worker.
Allow TCP port 8078 from the workers on the private LAN. For a coordinator
on a host with a direct LAN interface, bind to that interface's address.

```bash
(umask 077
  set -o noclobber
  .venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(32))' > data/retrieval/vision-token
)
export CONFERENCE_VISION_TOKEN_FILE="$PWD/data/retrieval/vision-token"
.venv/bin/python -m scraper.conference_vision_queue serve --host 0.0.0.0
```

When worker processes run on Jupiter alongside the coordinator, serve on
`127.0.0.1` and use `--url http://127.0.0.1:8078`. When worker processes run on
other LAN machines, publish the coordinator port from Jupiter's Windows host
to its WSL 2 address. Use Administrator PowerShell on Jupiter and refresh the
forward if the WSL address changes after a reboot.
[Microsoft WSL networking](https://learn.microsoft.com/en-us/windows/wsl/networking#accessing-a-wsl-2-distribution-from-your-local-area-network-lan)

```powershell
$lanIp = '192.168.68.70'
$wslIp = (wsl.exe -d Ubuntu -- hostname -I).Trim().Split(' ')[0]
netsh interface portproxy add v4tov4 listenaddress=$lanIp listenport=8078 connectaddress=$wslIp connectport=8078
New-NetFirewallRule -DisplayName 'Conference Vision Queue' -Direction Inbound -Action Allow `
  -LocalAddress $lanIp -Protocol TCP -LocalPort 8078 -Profile Private -RemoteAddress LocalSubnet
```

On each GPU worker, copy the scan manifest and its `scans/` directory and
place the token file at `data/retrieval/vision-token`. Create the worker
environment with `python3 -m venv data/retrieval/docling-venv` and install
CUDA PyTorch into it with the installer linked above. Install the pinned
Docling and Transformers versions next. The first conversion downloads
the pinned IBM model revision. Point `--url` at the coordinator's LAN
address.

```bash
data/retrieval/docling-venv/bin/python -m pip install 'docling==2.158.0' 'transformers==5.27.0'
export HF_HOME="$PWD/data/retrieval/docling-cache"
export CONFERENCE_VISION_TOKEN_FILE="$PWD/data/retrieval/vision-token"
data/retrieval/docling-venv/bin/python -u -m scraper.conference_vision_queue \
  worker --url http://192.168.68.70:8078
```

Each worker renews its lease while it transcribes. If it drops offline, an
available worker can reclaim its range after five minutes without a renewal.
Restart the coordinator against the same local database to resume after a
reboot. Use `status` to see ranges that reached the retry limit and
`retry-failed` after resolving the cause.

```bash
.venv/bin/python -m scraper.conference_vision_queue export \
  --output-dir data/retrieval/vision-transcriptions
```

The export includes Markdown, Docling JSON and provenance for each completed
range. Compare representative pages against the scans, the Internet Archive
OCR and Pulpit Vault's talk text before corpus ingestion.
[Pulpit Vault methodology](https://pulpit.restorationcommons.org/error-rate/)

## Run vLLM as a reusable Docker service

`compose.vllm.yaml` runs the official vLLM OpenAI-compatible server with
one NVIDIA GPU, a persistent cache, and a health check. The default model
is the pinned Granite Docling V2 2B revision used by the vision queue.
Use a host with a free GPU and a driver compatible with the image's
CUDA 13.2 runtime. Windows hosts use a Linux Docker engine with WSL 2 GPU
support.
[vLLM v0.35.0 release](https://github.com/vllm-project/vllm/releases/tag/v0.35.0) ·
[vLLM Docker setup](https://docs.vllm.ai/en/stable/deployment/docker/)

```bash
docker compose -f compose.vllm.yaml up -d --wait --wait-timeout 900
curl -fsS http://127.0.0.1:8002/v1/models
```

Use `http://127.0.0.1:8002/v1` as the base URL in an OpenAI-compatible
client and use the ID returned by `/v1/models` as the model name. The
service binds to loopback by default. For a LAN client, set
`VLLM_BIND_ADDRESS` and `VLLM_API_KEY` in a private Compose env file,
restrict port 8002 to the client hosts, and use the same key in the
client. Pass the file with `docker compose --env-file PATH -f
compose.vllm.yaml` when starting the service.

The vision worker can send page images to a local or remote vLLM service.
Set `CONFERENCE_VISION_TOKEN_FILE` as above. If the vLLM server uses an API
key, export `VLLM_API_KEY` in the worker environment too.
The worker checks that the API advertises the exact queued model
revision before taking work. It renders PDFs and assembles Docling
documents locally while vLLM handles inference.

```bash
data/retrieval/docling-venv/bin/python -u -m scraper.conference_vision_queue \
  worker --name jupiter --url http://127.0.0.1:8078 --vllm-url http://192.168.68.70:8002
```

This example assumes a LAN-bound vLLM instance. Select the name and endpoint for the GPU host
you want to join.

Run the coordinator against the pilot database first. Use a separate
pilot database for each backend when benchmarking the same pages.
Completed ranges record the inference backend and, for vLLM, the number
of parallel page requests. Tune `VLLM_MAX_NUM_SEQS`,
`VLLM_MAX_NUM_BATCHED_TOKENS`, and `VLLM_GPU_MEMORY_UTILIZATION` in Compose
and `--vllm-concurrency` on the worker using timings and peak VRAM from
the pilot.

To serve another model, set `VLLM_MODEL`, `VLLM_MODEL_REVISION`, and
`VLLM_MODEL_IMPL` in the Compose env file. Set `VLLM_MODEL_REVISION=main`
for the model's default branch, `VLLM_MODEL_IMPL=auto` for vLLM's default
backend selection, and tune `VLLM_MAX_MODEL_LEN` for the available VRAM.
The same Compose service can then serve that model to other apps.
