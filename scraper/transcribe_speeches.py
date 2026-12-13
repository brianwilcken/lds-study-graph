"""Transcribe BYU recordings with Docling and a vLLM speech endpoint."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import file_digest
import json
import os
from pathlib import Path
from queue import Empty, Queue
import sys
from tempfile import TemporaryDirectory
from time import monotonic

DEFAULT_MANIFEST = Path("data/retrieval/sources/bruce-r-mcconkie/manifest.json")
MODEL = "whisper-large-v3-turbo"
MODEL_REVISION = "41f01f3fe87f28c78e2fbf8b568835947dd65ed9"


def converter_for(base_url: str, timeout: float):
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import AsrPipelineOptions
    from docling.datamodel.pipeline_options_asr_model import ApiAsrOptions
    from docling.document_converter import AudioFormatOption, DocumentConverter
    from docling.pipeline.asr_pipeline import AsrPipeline

    key = os.environ.get("SPEECH_API_KEY")
    options = AsrPipelineOptions(
        enable_remote_services=True,
        asr_options=ApiAsrOptions(
            url=f"{base_url.rstrip('/')}/v1/audio/transcriptions",
            model=MODEL,
            language="en",
            headers={"Authorization": f"Bearer {key}"} if key else {},
            params={"temperature": 0},
            timeout=timeout,
        ),
    )
    return DocumentConverter(
        allowed_formats=[InputFormat.AUDIO],
        format_options={InputFormat.AUDIO: AudioFormatOption(pipeline_cls=AsrPipeline, pipeline_options=options)},
    )


def transcribe(converter, audio: Path, destination: Path, source: dict) -> None:
    from docling.datamodel.base_models import ConversionStatus

    destination.mkdir(parents=True, exist_ok=True)
    metadata = destination / "source.json"
    if metadata.exists() and json.loads(metadata.read_text(encoding="utf-8")) == source:
        if all((destination / name).is_file() for name in ("document.json", "transcript.md", "transcript.vtt")):
            print(f"Reused {audio.stem}", flush=True)
            return

    print(f"Transcribing {audio.stem}", flush=True)
    started = monotonic()
    result = converter.convert(audio, raises_on_error=False)
    if result.status != ConversionStatus.SUCCESS:
        detail = "; ".join(item.error_message for item in result.errors)
        raise RuntimeError(detail or result.status.value)

    doc = result.document
    markdown = doc.export_to_markdown().strip()
    vtt = doc.export_to_vtt()
    if not markdown or " --> " not in vtt:
        raise RuntimeError("Docling returned no timed transcript")

    # Publish the source record last so an interrupted write can be retried.
    with TemporaryDirectory(dir=destination) as staging:
        artifacts = {
            "document.json": json.dumps(doc.export_to_dict(), ensure_ascii=False, indent=2) + "\n",
            "transcript.md": markdown + "\n",
            "transcript.vtt": vtt,
            "source.json": json.dumps(source, ensure_ascii=False, indent=2) + "\n",
        }
        for name, body in artifacts.items():
            (Path(staging) / name).write_text(body, encoding="utf-8")
        metadata.unlink(missing_ok=True)
        for name in artifacts:
            (Path(staging) / name).replace(destination / name)
    print(f"Saved {audio.stem} in {monotonic() - started:.1f}s", flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--endpoint", action="append", required=True,
                        help="vLLM base URL without /v1. Repeat for multiple workers.")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--recording", action="append", help="Process only this MP3 filename or stem. Repeat as needed.")
    parser.add_argument("--timeout", type=float, default=1800, help="Seconds to wait per recording.")
    parser.add_argument("--enqueue", action="store_true", help="Queue completed recordings for graph and embeddings")
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error("--timeout must be positive")

    output = args.output_dir or args.manifest.parent / "byu-speeches" / "asr"
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    requested = {Path(name).stem for name in args.recording or []}
    recordings = {}
    for speech in manifest["byu_speeches"]["speeches"]:
        if "audio" not in speech:
            continue
        audio = args.manifest.parent / speech["audio"]["file"]
        if not requested or audio.stem in requested:
            recordings[audio.stem] = (audio, speech)
    if missing := requested - recordings.keys():
        parser.error(f"Unknown recordings: {', '.join(sorted(missing))}")
    if not recordings:
        parser.error("The manifest has no recordings to transcribe")

    queue = Queue()
    for job in recordings.values():
        queue.put(job)

    def run(endpoint: str) -> int:
        converter = converter_for(endpoint, args.timeout)
        failures = 0
        while True:
            try:
                audio, speech = queue.get_nowait()
            except Empty:
                return failures
            try:
                with audio.open("rb") as file:
                    if file_digest(file, "sha256").hexdigest() != speech["audio"]["sha256"]:
                        raise ValueError("Recording checksum does not match the manifest")
                source = {
                    **{key: speech[key] for key in ("title", "author", "date", "url", "audio")},
                    "model": MODEL, "model_revision": MODEL_REVISION,
                }
                artifacts = output / audio.stem
                transcribe(converter, audio, artifacts, source)
                if args.enqueue:
                    from scraper.corpus_queue import DEFAULT_QUEUE, enqueue
                    from scraper.mcconkie_corpus import speech_corpus

                    job, added = enqueue(DEFAULT_QUEUE, speech_corpus(artifacts))
                    print(f"{'Queued' if added else 'Already queued'} {audio.stem} ({job.name[:12]})", flush=True)
            except (OSError, ValueError, RuntimeError) as exc:
                failures += 1
                print(f"{audio.name} via {endpoint}: {exc}", file=sys.stderr, flush=True)

    endpoints = tuple(dict.fromkeys(url.rstrip("/") for url in args.endpoint))
    with ThreadPoolExecutor(max_workers=min(len(recordings), len(endpoints))) as pool:
        failures = sum(pool.map(run, endpoints[:len(recordings)]))
    print(f"{len(recordings) - failures}/{len(recordings)} recordings ready.", flush=True)
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
