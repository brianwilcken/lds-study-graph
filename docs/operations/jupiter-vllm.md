# Jupiter vLLM diagnosis — 2026-12-11

[Documentation](../README.md#operations)

This report predates Jupiter's promotion to coordinator. For current
connections, use [Jupiter's worker checks](pipelines.md#verify-jupiters-worker-connections).
The Ceres firewall script below applies only to the former deployment.

Former Ceres API base: `http://192.168.68.70:8002/v1`.
Model ID: `ibm-granite/granite-docling-v2-2b@1188de9c73d1944d15bbd03ea8691fffe9d1ac09`.

## Root causes and applied fixes

1. The old container's health check invoked `python`, which was absent from
   PATH. Its health history repeatedly reported an OCI executable-not-found
   error. The model itself was loaded and `/health` returned 200 internally.
   The repository already contained a working curl health check. Recreated
   only the idle vLLM service with that configuration and the existing LAN
   binding, using `--pull never`. It is now healthy, with zero failing checks.
2. Windows Firewall had an enabled explicit TCP block for
   `com.docker.backend.exe` on Private and Public profiles. That process owned
   the listening socket at `192.168.68.70:8002`. The existing scoped allow rule
   was present but could not override the block. Applied
   `scripts/repair-jupiter-vllm-firewall.ps1` through administrator elevation:
   the TCP block now covers ports 1–8001 and 8003–65535; the existing 8002
   exception permits only Ceres to Jupiter on Private networks. All profiles
   retain their default inbound Block policy. UDP and Hyper-V rules are unchanged.
   No duplicate allow rules were added and neither firewall was disabled.

Microsoft documents explicit block precedence in its
[firewall rules guidance](https://learn.microsoft.com/windows/security/operating-system-security/network-security/windows-firewall/rules).

## Observed system

- Ryzen 9 7900X, 12 cores / 24 threads; approximately 63.2 GiB physical RAM,
  54.9 GiB available to the WSL VM as total memory.
- RTX 4060 Ti, 16 GiB VRAM; Windows NVIDIA driver 610.88, WSL interface
  610.57.01. Container PyTorch reports CUDA 13.2, CUDA available, BF16 supported.
- Docker Desktop Linux backend, Docker 29.10.1, Compose 5.8.1; WSL CLI context
  `default`. Ubuntu and docker-desktop both run under WSL 2; networking is NAT.
- Only vLLM was listed as a GPU compute process; no Ollama process was found.
  No running or waiting vLLM requests existed immediately before recreation.
- Pinned checkpoint and processor files already existed in volume
  `vllm_vllm-cache`, mounted at `/root/.cache`; retained without redownload.
- Logs confirm BF16, no quantization, Transformers multimodal backend,
  FlashAttention 2 and successful weight loading. Existing settings retained:
  context 32768, GPU fraction 0.85, sequences 2, batched tokens 8192, GPU count 1,
  shared memory 2 GiB, ten-minute health startup grace.
- Both Hyper-V rules were enabled with EnforcementStatus OK. One is a merged
  Windows host rule; the other targets WSL creator
  `{40E0AC32-46A5-438A-A0B2-2B479E8F2E90}`. Host policy merge is enabled.
- Ceres resolves in Jupiter's ARP table. After repair a Windows TCP connection
  from `192.168.68.69` appeared, and proxied document requests returned HTTP 200.

## Validation and limits

- Container healthy; internal health/model discovery and native Windows
  `192.168.68.70:8002` health/model discovery succeeded.
- Actual image request used the cached `docling_technical_report_p1.png`,
  `<doclang>` prompt, temperature 0, max_tokens 16384, skip_special_tokens false.
  Result: 10.26 seconds, 3368 input / 565 output tokens, finish_reason `stop`,
  complete well-formed XML with a `doclang` root and 13 page elements.
- Sample and response saved locally under `data/retrieval/jupiter-diagnostics/`
  (git-ignored). Visual comparison found small errors, including `maksym`
  capitalization and `Lohesh` for `Lokesh`. Completion is not proof of exact OCR;
  nineteenth-century scans still require a representative fidelity evaluation.
- The user confirmed from Ceres with native `curl.exe`: `/health` returned
  HTTP 200 and `/v1/models` returned the exact pinned model ID with context 32768.
  The reusable smoke script also passed a second image inference inside Docker.
  An image test explicitly executed on Ceres remains unverified; successful
  proxied document requests and the Ceres socket were observed on Jupiter.
- A request from Jupiter's NAT WSL address to the Windows LAN port timed out
  before repair. That source is not the permitted Ceres address; do not expand
  LAN firewall scope merely to make this separate path pass.
- Firewall changes persist. Container uses `restart: unless-stopped` and its
  existing cache volume. Windows has a Docker Desktop HKCU Run entry, but
  Docker settings report AutoStart false. Login/reboot recovery is not tested;
  confirm Docker Desktop starts at login. No computer restart was performed.

## Reproducible operations

From this repository on Jupiter:

```bash
docker compose --env-file compose.jupiter.env -f compose.vllm.yaml up -d --pull never --wait --wait-timeout 900
```

The host env file persists the LAN binding for future recreation. A plain
Compose invocation without it defaults to loopback. Do not remove the cache
volume. The model's existing BF16 configuration requires no tuning for this fix.

From Windows PowerShell on Ceres:

```powershell
curl.exe -sS --connect-timeout 5 --max-time 15 -w " HTTP %{http_code}" http://192.168.68.70:8002/health
curl.exe -sS --connect-timeout 5 --max-time 15 http://192.168.68.70:8002/v1/models
python scripts/check-vllm-document.py C:\path\to\page.png --output page-result.json
```

The smoke script preserves the response and fails on non-stop completion or
invalid DocLang XML. It uses the advertised model ID and supports VLLM_API_KEY
if authentication is configured later. No API key was configured or added in
this repair; access is scoped by the existing host firewall exception.
