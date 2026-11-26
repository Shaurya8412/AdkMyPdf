# Try to split on the largest natural boundary first.
SEPARATORS = ["\n\n", "\n", ". ", " "]


def _split(text: str, size: int, seps: list[str]) -> list[str]:
    """Break text into pieces no longer than `size`, keeping separators attached."""
    if len(text) <= size:
        return [text]
    if not seps:  # no separator left: hard split
        return [text[i : i + size] for i in range(0, len(text), size)]

    sep, rest = seps[0], seps[1:]
    parts = text.split(sep)
    pieces: list[str] = []
    for i, part in enumerate(parts):
        if i < len(parts) - 1:
            part += sep
        pieces.extend(_split(part, size, rest) if len(part) > size else [part])
    return pieces


def split_text(text: str, chunk_size: int, overlap: int) -> list[str]:
    if chunk_size <= 0 or not 0 <= overlap < chunk_size:
        raise ValueError("overlap must be >= 0 and smaller than chunk_size")

    chunks: list[str] = []
    current: list[str] = []
    current_len = 0
    for piece in _split(text, chunk_size, SEPARATORS):
        if current and current_len + len(piece) > chunk_size:
            chunks.append("".join(current).strip())
            # Keep a tail of the previous chunk (<= overlap chars) as shared context.
            while current and (
                current_len > overlap or current_len + len(piece) > chunk_size
            ):
                current_len -= len(current.pop(0))
        current.append(piece)
        current_len += len(piece)
    if current:
        chunks.append("".join(current).strip())
    return [c for c in chunks if c]


def chunk_pages(
    pages: list[tuple[int, str]], chunk_size: int, overlap: int
) -> list[tuple[int, str]]:
    """Chunk each page separately so every chunk has exactly one page number."""
    result: list[tuple[int, str]] = []
    for page_number, text in pages:
        for piece in split_text(text, chunk_size, overlap):
            result.append((page_number, piece))
    return result