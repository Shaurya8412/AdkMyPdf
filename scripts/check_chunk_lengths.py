import sqlite3
import sys

from sentence_transformers import SentenceTransformer

model = SentenceTransformer("all-MiniLM-L6-v2")  # keep equal to EMBEDDING_MODEL
limit = model.max_seq_length

db = sqlite3.connect("storage/app.db")
if len(sys.argv) > 1:
    rows = db.execute(
        "SELECT text FROM chunks WHERE document_id = ?", (int(sys.argv[1]),)
    ).fetchall()
else:
    rows = db.execute("SELECT text FROM chunks").fetchall()

lengths = [len(model.tokenizer.encode(r[0])) for r in rows]
over = sum(n > limit for n in lengths)
print(f"model limit={limit} tokens, chunks={len(lengths)}, longest={max(lengths)}, "
      f"over limit={over} ({over / len(lengths):.0%})")