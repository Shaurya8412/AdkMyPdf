import os

os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-at-least-32-characters-long")

import re

import numpy as np
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.rate_limit import limiter
from app.db.database import Base, get_db
from app.main import app
from app.services import embeddings

FAKE_DIM = 1024
_VOCAB: dict[str, int] = {}  


def fake_embed_texts(texts: list[str]) -> np.ndarray:
    """Deterministic stand-in for the real model: bag-of-words, L2-normalized.

    Texts sharing words score higher, so retrieval can be tested without downloading
    anything. It tests our plumbing, not real semantic quality.
    """
    vectors = np.zeros((len(texts), FAKE_DIM), dtype="float32")
    for row, text in enumerate(texts):
        for token in re.findall(r"[a-z0-9]+", text.lower()):
            slot = _VOCAB.setdefault(token, len(_VOCAB))
            vectors[row, slot] += 1.0
    norms = np.linalg.norm(vectors, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return vectors / norms


def pytest_collection_modifyitems(config, items):
    if os.environ.get("RUN_SLOW") == "1":
        return
    skip = pytest.mark.skip(reason="slow: set RUN_SLOW=1 to use the real embedding model")
    for item in items:
        if "slow" in item.keywords:
            item.add_marker(skip)


@pytest.fixture(autouse=True)
def fake_embeddings(request, monkeypatch):
    if request.node.get_closest_marker("slow"):
        return  
    monkeypatch.setattr(embeddings, "embed_texts", fake_embed_texts)


@pytest.fixture(autouse=True)
def no_real_llm(monkeypatch):
    """Blank the API key so no test can ever call the real LLM by accident."""
    monkeypatch.setattr(settings, "llm_api_key", "")


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path, monkeypatch):
    """Every test writes uploads and indexes to a temp folder, never to real storage/."""
    monkeypatch.setattr(settings, "storage_dir", tmp_path)


@pytest.fixture()
def testing_session():
    """Fresh in-memory database per test; your real storage/app.db is never touched."""
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool, 
    )
    Base.metadata.create_all(engine)
    yield sessionmaker(bind=engine, autoflush=False, autocommit=False)
    engine.dispose()


@pytest.fixture()
def client(testing_session):
    def override_get_db():
        db = testing_session()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    yield TestClient(app)
    app.dependency_overrides.clear()
@pytest.fixture(autouse=True)
def reset_rate_limits():
    limiter.reset()
    yield
    limiter.reset()