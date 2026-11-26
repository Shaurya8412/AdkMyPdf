from pydantic import BaseModel, Field, field_validator


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    top_k: int = Field(5, ge=1, le=10)  # how many chunks to retrieve
    document_id: int | None = None  # omit to search all of your documents

    @field_validator("question")
    @classmethod
    def not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("question must not be blank")
        return v


class ChatSource(BaseModel):
    document_id: int
    filename: str
    page_number: int
    chunk_index: int
    # None for an added neighbor chunk (it was not itself retrieved by similarity).
    score: float | None = None
    is_neighbor: bool = False
    text: str


class ChatResponse(BaseModel):
    question: str
    answer: str
    # True only if the answer cites at least one retrieved excerpt that exists.
    grounded: bool
    sources: list[ChatSource]  # the excerpts the answer cites (empty if not grounded)
    note: str | None = None
    skipped_document_ids: list[int] = []  # could not be searched (see /search) 