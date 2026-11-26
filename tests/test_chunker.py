import pytest

from app.services.chunker import chunk_pages, split_text

WORDS = " ".join(f"w{i}" for i in range(1000))


def test_short_text_is_one_chunk():
    assert split_text("Hello world.", 1000, 200) == ["Hello world."]


def test_blank_text_gives_no_chunks():
    assert split_text("   \n  ", 1000, 200) == []


def test_chunks_respect_size_limit():
    chunks = split_text(WORDS, 100, 30)
    assert len(chunks) > 1
    assert all(len(c) <= 100 for c in chunks)


def test_consecutive_chunks_overlap():
    chunks = split_text(WORDS, 100, 30)
    for prev, nxt in zip(chunks, chunks[1:]):
        assert nxt.split()[0] in prev.split()  # shared words at the boundary


def test_no_words_are_lost():
    chunks = split_text(WORDS, 100, 30)
    assert set(" ".join(chunks).split()) == set(WORDS.split())


def test_unbroken_text_is_hard_split():
    chunks = split_text("a" * 2500, 1000, 200)
    assert all(len(c) <= 1000 for c in chunks)
    assert "".join(chunks) == "a" * 2500


def test_invalid_overlap_raises():
    with pytest.raises(ValueError):
        split_text("text", 100, 100)


def test_chunk_pages_keeps_page_numbers():
    result = chunk_pages([(1, "First."), (3, "Third.")], 1000, 200)
    assert result == [(1, "First."), (3, "Third.")]