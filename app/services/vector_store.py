import os
from pathlib import Path

import faiss
import numpy as np

from app.core.config import settings

def index_path(document_id: int) -> Path:
    return settings.index_dir / f"{document_id}.faiss"


def build_index(document_id: int, vectors: np.ndarray) -> None:
    """Save normalized vectors as an exact inner-product (= cosine) index."""
    if vectors.ndim != 2 or vectors.shape[0] == 0:
        raise ValueError("vectors must be a non-empty 2-D array")
    vectors = np.ascontiguousarray(vectors, dtype="float32")
    index = faiss.IndexFlatIP(vectors.shape[1])
    index.add(vectors)

    settings.index_dir.mkdir(parents=True, exist_ok=True)
    final = index_path(document_id)
    tmp = final.with_name(final.name + ".tmp")
    # Serialize to bytes and write ourselves: avoids FAISS's own file handling
    # (path-encoding problems on Windows) and lets us rename atomically.
    tmp.write_bytes(faiss.serialize_index(index).tobytes())
    os.replace(tmp, final)  # a crash never leaves a half-written .faiss file


def search(
    document_id: int, query_vector: np.ndarray, k: int
) -> list[tuple[int, float]] | None:
    """Return [(position, score)] best-first, or None if the index file is missing."""
    try:
        data = index_path(document_id).read_bytes()
    except FileNotFoundError:
        return None
    index = faiss.deserialize_index(np.frombuffer(data, dtype=np.uint8))
    k = min(k, index.ntotal)
    if k == 0:
        return []
    query = np.ascontiguousarray(query_vector, dtype="float32").reshape(1, -1)
    scores, ids = index.search(query, k)
    return [(int(i), float(s)) for i, s in zip(ids[0], scores[0]) if i != -1]


def delete_index(document_id: int) -> None:
    index_path(document_id).unlink(missing_ok=True)