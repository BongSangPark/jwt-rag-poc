"""로컬 다국어 임베딩. 외부 API를 쓰지 않는다."""

import os
from functools import lru_cache
from pathlib import Path
from threading import RLock

MODEL = "intfloat/multilingual-e5-small"
DIMENSIONS = 384
_LOCK = RLock()


def cache_dir() -> Path:
    root = Path(os.getenv("LOCALAPPDATA", Path.home() / ".cache"))
    return Path(os.getenv("FASTEMBED_CACHE_PATH") or root / "jwt-rag-poc" / "models")


@lru_cache(maxsize=1)
def _model():
    from fastembed import TextEmbedding
    from fastembed.common.model_description import ModelSource, PoolingType

    if not any(m["model"] == MODEL for m in TextEmbedding.list_supported_models()):
        TextEmbedding.add_custom_model(
            model=MODEL, pooling=PoolingType.MEAN, normalization=True,
            sources=ModelSource(hf=MODEL), dim=DIMENSIONS, model_file="onnx/model.onnx",
        )
    return TextEmbedding(model_name=MODEL, cache_dir=str(cache_dir()))


def _embed(prefix: str, texts: list[str]) -> list[list[float]]:
    with _LOCK:
        return [vector.tolist() for vector in _model().embed([prefix + text for text in texts])]


def embed_passages(texts: list[str]) -> list[list[float]]:
    return _embed("passage: ", texts)


def embed_query(text: str) -> list[float]:
    return _embed("query: ", [text])[0]
