import threading

import numpy as np

from app.core.config import settings

_model = None
_lock = threading.Lock()


def embed_texts(texts: list[str]) -> np.ndarray:
    """Return an (n, dim) float32 array of L2-normalized embeddings, one row per text.

    Normalized vectors make inner product equal cosine similarity (see vector_store).
    The model loads lazily on first use (the first call downloads it) and is shared.
    """
    global _model
    with _lock:  # one encode at a time: simple and safe for a shared model
        if _model is None:
            # Imported here so tests (and app startup) don't pay for loading PyTorch.
            from sentence_transformers import SentenceTransformer

            _model = SentenceTransformer(settings.embedding_model)
        vectors = _model.encode(
            texts,
            batch_size=settings.embedding_batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
    return np.asarray(vectors, dtype="float32")