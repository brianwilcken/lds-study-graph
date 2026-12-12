"""Serve SPLADE++ on Windows through ONNX Runtime DirectML or CPU."""

import argparse
from contextlib import asynccontextmanager
import json
import logging
from pathlib import Path
from typing import Literal

from fastapi import FastAPI
from fastembed.sparse.splade_pp import SpladePP
import onnxruntime as ort
from pydantic import BaseModel
import uvicorn


MODEL = "prithivida/Splade_PP_en_v1"
PROVIDER = "DmlExecutionProvider"
GPU_DEVICE = 0
LOG = logging.getLogger("uvicorn.error")


class DirectMLSplade(SpladePP):
    @classmethod
    def add_extra_session_options(cls, options, extra_options):
        super().add_extra_session_options(options, extra_options)
        options.enable_mem_pattern = False
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        options.enable_profiling = True


class EmbeddingRequest(BaseModel):
    input: str | list[str]
    input_type: Literal["query", "passage"] = "passage"


def create_app(model_dir: Path, provider: str = PROVIDER) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        gpu = provider == PROVIDER
        encoder_type = DirectMLSplade if gpu else SpladePP
        encoder = encoder_type(
            model_name=MODEL, cache_dir=str(model_dir.parent),
            specific_model_path=str(model_dir), local_files_only=True,
            providers=[(PROVIDER, {"device_id": GPU_DEVICE})] if gpu else [provider],
        )
        session = encoder.model
        if session is None or session.get_providers()[0] != provider:
            raise RuntimeError(f"SPLADE++ could not start with {provider}")
        session.disable_fallback()

        sample = next(encoder.query_embed("SPLADE++ startup check"))
        if gpu:
            profile = Path(session.end_profiling())
            try:
                events = json.loads(profile.read_bytes())
                if not any(event.get("args", {}).get("provider") == provider for event in events):
                    raise RuntimeError("SPLADE++ startup check did not execute a DirectML operator")
            finally:
                profile.unlink()
        if sample.indices.size == 0:
            raise RuntimeError("SPLADE++ returned an empty startup embedding")

        app.state.encoder = encoder
        LOG.info("%s ready on %s", MODEL, provider)
        yield

    app = FastAPI(title="FastEmbed SPLADE++", lifespan=lifespan)

    @app.get("/health")
    async def health():
        return {
            "status": "ok",
            "models": {"dense": None, "sparse": MODEL, "reranker": None},
            "sparse_provider": app.state.encoder.model.get_providers()[0],
        }

    @app.post("/v1/sparse-embeddings")
    async def sparse_embeddings(req: EmbeddingRequest):
        # Keep inference serial on the DirectML session and cap its per-batch memory use.
        texts = [req.input] if isinstance(req.input, str) else req.input
        encoder = app.state.encoder
        vectors = (
            encoder.query_embed(texts, batch_size=8)
            if req.input_type == "query"
            else encoder.embed(texts, batch_size=8)
        )
        data = [
            {"object": "sparse_embedding", "index": index,
             "indices": vector.indices.tolist(), "values": vector.values.tolist()}
            for index, vector in enumerate(vectors)
        ]
        tokens = sum(len(text) // 4 + 1 for text in texts)
        return {"object": "list", "data": data, "model": MODEL,
                "usage": {"prompt_tokens": tokens, "total_tokens": tokens}}

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    parser.add_argument("--provider", choices=(PROVIDER, "CPUExecutionProvider"), default=PROVIDER)
    args = parser.parse_args()
    uvicorn.run(create_app(args.model_dir.resolve(), args.provider), host=args.host, port=args.port, workers=1)
