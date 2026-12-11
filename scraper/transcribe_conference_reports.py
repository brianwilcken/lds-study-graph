"""Transcribe historical conference page images with Docling's VLM pipeline."""

from __future__ import annotations

import argparse
from importlib.metadata import version
import json
from pathlib import Path
import sys
import time


REPORTS = Path("data/retrieval/sources/additional-church/conference-reports")
VLM_PRESET = "granite_docling_v2_500m"


def _write_text(path: Path, text: str) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(text, encoding="utf-8")
    temporary.replace(path)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=REPORTS / "scan-downloads.json")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--report", action="append", help="Archive identifier. Repeat for multiple reports.")
    parser.add_argument("--pages", type=int, nargs=2, metavar=("FIRST", "LAST"), help="Transcribe part of one report.")
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu", help="Inference device (default: cpu)")
    parser.add_argument("--threads", type=int, default=2, help="CPU threads for Docling (default: 2)")
    args = parser.parse_args(argv)
    if args.threads < 1:
        parser.error("--threads must be positive")
    if args.pages and (len(args.report or []) != 1 or not 1 <= args.pages[0] <= args.pages[1]):
        parser.error("--pages requires one --report and an ascending, 1-based page range")
    if args.device == "cuda":
        from torch import cuda

        if not cuda.is_available():
            parser.error("--device cuda requires a CUDA-enabled PyTorch installation and a visible NVIDIA GPU")

    from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
    from docling.datamodel.base_models import ConversionStatus, InputFormat
    from docling.datamodel.pipeline_options import VlmConvertOptions, VlmPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption
    from docling.pipeline.vlm_pipeline import VlmPipeline

    scans = json.loads(args.manifest.read_text(encoding="utf-8"))
    selected = set(args.report or scans)
    unavailable = sorted(identifier for identifier in selected if scans.get(identifier, {}).get("status") != "saved")
    if unavailable:
        parser.error("scan unavailable for " + ", ".join(unavailable))
    output = args.output_dir or args.manifest.parent / "docling"
    output.mkdir(parents=True, exist_ok=True)
    vlm = VlmConvertOptions.from_preset(VLM_PRESET, force_backend_text=False)
    options = VlmPipelineOptions(
        vlm_options=vlm, generate_page_images=False,
        accelerator_options=AcceleratorOptions(device=AcceleratorDevice(args.device), num_threads=args.threads),
    )
    converter = DocumentConverter(format_options={
        InputFormat.PDF: PdfFormatOption(pipeline_cls=VlmPipeline, pipeline_options=options),
    })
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
            "vlm_preset": VLM_PRESET,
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
