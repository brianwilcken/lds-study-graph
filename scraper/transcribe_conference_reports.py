"""Transcribe historical conference page images with Docling's VLM pipeline."""

from __future__ import annotations

import argparse
from importlib.metadata import version
import json
import os
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit


REPORTS = Path("data/retrieval/sources/additional-church/conference-reports")
VLM_PRESETS = ("granite_docling_v2_500m", "granite_docling_v2_2b")


def _write_text(path: Path, text: str) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


def make_converter(
    preset: str, device: str, threads: int, *, revision: str | None = None,
    vllm_url: str | None = None, vllm_concurrency: int = 2,
):
    if device == "cuda" and not vllm_url:
        from torch import cuda

        if not cuda.is_available():
            raise ValueError("CUDA-enabled PyTorch and a visible NVIDIA GPU are required")
    from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import VlmConvertOptions, VlmPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption
    from docling.pipeline.vlm_pipeline import VlmPipeline

    if vllm_url:
        import requests
        from docling.datamodel.vlm_engine_options import ApiVlmEngineOptions, VlmEngineType

        base_url = vllm_url.rstrip("/").removesuffix("/v1")
        address = urlsplit(base_url)
        if (address.scheme not in ("http", "https") or not address.hostname or address.path
                or address.query or address.fragment or address.username):
            raise ValueError("--vllm-url must be an HTTP(S) base URL, optionally ending in /v1")
        if not revision or vllm_concurrency < 1:
            raise ValueError("vLLM workers require a pinned model revision and positive concurrency")
        repo = VlmConvertOptions.get_preset(preset).model_spec.default_repo_id
        model = f"{repo}@{revision}"
        key = os.environ.get("VLLM_API_KEY")
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        with requests.Session() as session:
            session.trust_env = False
            response = session.get(f"{base_url}/v1/models", headers=headers, timeout=10)
            response.raise_for_status()
            if not any(entry.get("id") == model for entry in response.json()["data"]):
                raise ValueError(f"vLLM at {base_url} must serve {model}")
        engine = ApiVlmEngineOptions(
            engine_type=VlmEngineType.API, url=f"{base_url}/v1/chat/completions",
            headers=headers, timeout=180, concurrency=vllm_concurrency,
            params={"model": model, "skip_special_tokens": False, "include_stop_str_in_output": True},
        )
        vlm = VlmConvertOptions.from_preset(
            preset, engine_options=engine, batch_size=vllm_concurrency, force_backend_text=False,
        )
    else:
        vlm = VlmConvertOptions.from_preset(preset, force_backend_text=False)
    if revision:
        vlm.model_spec.revision = revision
    options = VlmPipelineOptions(
        vlm_options=vlm, generate_page_images=False, enable_remote_services=bool(vllm_url),
        accelerator_options=AcceleratorOptions(device=AcceleratorDevice(device), num_threads=threads),
    )
    return DocumentConverter(format_options={
        InputFormat.PDF: PdfFormatOption(pipeline_cls=VlmPipeline, pipeline_options=options),
    })


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=REPORTS / "scan-downloads.json")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--report", action="append", help="Archive identifier. Repeat for multiple reports.")
    parser.add_argument("--pages", type=int, nargs=2, metavar=("FIRST", "LAST"), help="Transcribe part of one report.")
    parser.add_argument("--preset", choices=VLM_PRESETS, default=VLM_PRESETS[0],
                        help="Docling vision model (default: %(default)s)")
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu", help="Inference device (default: cpu)")
    parser.add_argument("--threads", type=int, default=2, help="CPU threads for Docling (default: 2)")
    args = parser.parse_args(argv)
    if args.threads < 1:
        parser.error("--threads must be positive")
    if args.pages and (len(args.report or []) != 1 or not 1 <= args.pages[0] <= args.pages[1]):
        parser.error("--pages requires one --report and an ascending, 1-based page range")
    from docling.datamodel.base_models import ConversionStatus

    scans = json.loads(args.manifest.read_text(encoding="utf-8"))
    selected = set(args.report or scans)
    unavailable = sorted(identifier for identifier in selected if scans.get(identifier, {}).get("status") != "saved")
    if unavailable:
        parser.error("scan unavailable for " + ", ".join(unavailable))
    output = args.output_dir or args.manifest.parent / "docling"
    output.mkdir(parents=True, exist_ok=True)
    try:
        converter = make_converter(args.preset, args.device, args.threads)
    except ValueError as exc:
        parser.error(str(exc))
    page_options = {"page_range": tuple(args.pages)} if args.pages else {}
    failed = []
    for identifier in sorted(selected, key=lambda item: scans[item]["conference"]):
        report = scans[identifier]
        name = identifier + (f"-pages-{args.pages[0]}-{args.pages[1]}" if args.pages else "")
        markdown_path = output / f"{name}.md"
        document_path = output / f"{name}.json"
        record_path = output / f"{name}.provenance.json"
        provenance = {
            "identifier": identifier, "conference": report["conference"], "catalog_url": report["catalog_url"],
            "scan_url": report["archive_pdf_url"], "scan_sha1": report["sha1"], "pages": args.pages,
            "docling": version("docling"), "transformers": version("transformers"),
            "vlm_preset": args.preset,
        }
        if (record_path.exists() and markdown_path.exists() and document_path.exists()
                and json.loads(record_path.read_text(encoding="utf-8")) == provenance):
            print(f"Reused {name}", flush=True)
            continue
        start = time.monotonic()
        print(f"Running Docling VLM for {name}", flush=True)
        result = converter.convert(args.manifest.parent / report["pdf"], raises_on_error=False, **page_options)
        if result.status != ConversionStatus.SUCCESS:
            failed.append(name)
            details = "; ".join(error.error_message for error in result.errors)
            print(f"{name} failed ({result.status.value}): {details}", file=sys.stderr, flush=True)
            continue
        document = result.document
        _write_text(markdown_path, document.export_to_markdown() + "\n")
        _write_text(document_path, json.dumps(document.export_to_dict(), ensure_ascii=False) + "\n")
        _write_text(record_path, json.dumps(provenance, ensure_ascii=False, indent=2) + "\n")
        print(f"Saved {name} in {time.monotonic() - start:.1f}s", flush=True)
    if failed:
        parser.exit(1, f"Docling failed for {len(failed)} reports: {', '.join(failed)}\n")


if __name__ == "__main__":
    main()
