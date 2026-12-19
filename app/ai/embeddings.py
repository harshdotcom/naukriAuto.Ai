"""Sentence embeddings, loaded lazily so importing this module stays cheap."""

from functools import lru_cache

MODEL_NAME = "all-MiniLM-L6-v2"


@lru_cache(maxsize=1)
def _model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(MODEL_NAME)


def get_embedding(text: str) -> list[float]:
    return _model().encode(text).tolist()
