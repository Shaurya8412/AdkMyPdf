import numpy as np
import pytest

from app.core.config import settings
from app.services import vector_store


def unit_vectors(rows: int, dim: int = 8) -> np.ndarray:
    v = np.random.default_rng(0).normal(size=(rows, dim)).astype("float32")
    return v / np.linalg.norm(v, axis=1, keepdims=True)


def test_exact_vector_is_found_first_with_score_one():
    vectors = unit_vectors(5)
    vector_store.build_index(1, vectors)
    hits = vector_store.search(1, vectors[3], 3)
    assert hits[0][0] == 3
    assert hits[0][1] == pytest.approx(1.0, abs=1e-5)
    assert [s for _, s in hits] == sorted((s for _, s in hits), reverse=True)


def test_k_larger_than_index_returns_everything():
    vector_store.build_index(1, unit_vectors(3))
    assert len(vector_store.search(1, unit_vectors(3)[0], 10)) == 3


def test_missing_index_returns_none():
    assert vector_store.search(999, unit_vectors(1)[0], 3) is None


def test_delete_removes_file_and_is_idempotent():
    vector_store.build_index(1, unit_vectors(2))
    assert vector_store.index_path(1).exists()
    vector_store.delete_index(1)
    vector_store.delete_index(1)  # second call must not fail
    assert not vector_store.index_path(1).exists()


def test_empty_vectors_are_rejected():
    with pytest.raises(ValueError):
        vector_store.build_index(1, np.zeros((0, 8), dtype="float32"))


def test_no_temp_file_left_behind():
    vector_store.build_index(1, unit_vectors(2))
    names = [p.name for p in settings.index_dir.iterdir()]
    assert names == ["1.faiss"]