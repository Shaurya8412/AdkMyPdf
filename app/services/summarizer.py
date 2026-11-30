import logging

from app.services import llm_client

logger = logging.getLogger("app.documents")

MAX_SAMPLE_CHUNKS = 12
MAX_SAMPLE_CHARS = 6000
MAX_SUMMARY_CHARS = 1500

SYSTEM = (
    "You write a short, factual summary of a PDF document from the excerpts given. "
    "Cover what the document is, its main topics, and the key points a reader would "
    "want to know. Use only the excerpts. Do not add outside knowledge. "
    "Write 5 to 8 sentences in plain language."
)


def _sample(pieces):
    if len(pieces) <= MAX_SAMPLE_CHUNKS:
        chosen = pieces
    else:
        step = len(pieces) / MAX_SAMPLE_CHUNKS
        chosen = [pieces[int(i * step)] for i in range(MAX_SAMPLE_CHUNKS)]
    texts = []
    total = 0
    for _, text in chosen:
        if total + len(text) > MAX_SAMPLE_CHARS:
            break
        texts.append(text)
        total += len(text)
    return "\n\n".join(texts)


def make_summary(pieces):
    try:
        sample = _sample(pieces)
        if not sample.strip():
            return None
        raw = llm_client.complete([
            {"role": "system", "content": SYSTEM},
            {"role": "user", "content": sample},
        ])
        summary = raw.strip()
        if not summary:
            return None
        return summary[:MAX_SUMMARY_CHARS]
    except Exception:
        logger.exception("Summary generation failed")
        return None