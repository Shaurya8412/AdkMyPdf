import json
import os
import sys
import time

import httpx

BASE = os.getenv("API_URL", "http://127.0.0.1:8000")
OUT_FILE = "chat_eval.txt"


def main(document_id: int, questions_file: str) -> None:
    
    sys.stdout.reconfigure(errors="replace")

    with open(questions_file, encoding="utf-8") as f:
        questions = json.load(f)

    with httpx.Client(base_url=BASE, timeout=90) as c, open(
        OUT_FILE, "w", encoding="utf-8"
    ) as out:
        login = c.post(
            "/auth/login",
            data={"username": os.environ["EVAL_EMAIL"], "password": os.environ["EVAL_PASSWORD"]},
        )
        login.raise_for_status()
        c.headers["Authorization"] = f"Bearer {login.json()['access_token']}"

        for i, item in enumerate(questions):
            if i:
                time.sleep(12)  
            r = c.post("/chat", json={"question": item["q"], "document_id": document_id})
            if r.status_code != 200:
                line = f"HTTP {r.status_code}  {r.text[:120]}  | {item['q'][:40]}"
            else:
                body = r.json()
                pages = sorted({s["page_number"] for s in body["sources"]})
                answer = body["answer"].replace("\n", " ")
                shown = answer if len(answer) <= 130 else answer[:70] + " ... " + answer[-50:]
                line = (
                    f"expected p{item.get('page')}  grounded={body['grounded']}  "
                    f"cited pages={pages}  unverified_note={body['note'] is not None}  "
                    f"| {shown!r}  | {item['q'][:40]}"
                )
            print(line)
            out.write(line + "\n")
            out.flush()  


if __name__ == "__main__":
    main(int(sys.argv[1]), sys.argv[2])