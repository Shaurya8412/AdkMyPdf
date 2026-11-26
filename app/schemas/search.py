from pydantic import BaseModel, Field, field_validator


class SearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=1000)
    top_k: int = Field(5, ge=1, le=20)
    document_id: int | None = None  # omit to search all of your documents

    @field_validator("query")
    @classmethod
    def not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("query must not be blank")
        return v


class SearchResult(BaseModel):
    document_id: int
    filename: str
    chunk_index: int
    page_number: int
    score: float  # cosine similarity, -1..1; higher = more similar
    text: str


class SearchResponse(BaseModel):
    query: str
    results: list[SearchResult]
    # Documents that could not be searched (different embedding model, missing index).
    skipped_document_ids: list[int]