import json
import os
import sys

import httpx

BASE = os.getenv("API_URL", "http://127.0.0.1:8000")


def main(document_id: int, questions_file: str) -> None:
    with open(questions_file, encoding="utf-8") as f:
        questions = json.load(f)
    with httpx.Client(base_url=BASE, timeout=60) as c:
        login = c.post(
            "/auth/login",
            data={"username": os.environ["EVAL_EMAIL"], "password": os.environ["EVAL_PASSWORD"]},
        )
        login.raise_for_status()
        c.headers["Authorization"] = f"Bearer {login.json()['access_token']}"

        hit1 = hit3 = total = 0
        for item in questions:
            r = c.post("/search", json={"query": item["q"], "top_k": 3, "document_id": document_id})
            r.raise_for_status()
            results = r.json()["results"]
            pages = [x["page_number"] for x in results]
            scores = [round(x["score"], 3) for x in results]
            expected = item.get("page")
            if expected is None:
                print(f"OFF-TOPIC  top score {scores[:1]}  {item['q'][:50]}")
                continue
            total += 1
            hit1 += bool(pages[:1] == [expected])
            hit3 += expected in pages
            print(f"expected p{expected}  got {pages}  scores {scores}  {item['q'][:50]}")
        if total:
            print(f"\nhit@1 = {hit1}/{total}   hit@3 = {hit3}/{total}")


if __name__ == "__main__":
    main(int(sys.argv[1]), sys.argv[2])