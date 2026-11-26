from pathlib import Path

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "Ask My PDF"
    log_level: str = "INFO"
    database_url: str = "sqlite:///./storage/app.db"
    storage_dir: Path = Path("storage")

    
    jwt_secret_key: str
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 60

    
    max_upload_mb: int = 20
    max_pdf_pages: int = 150
    chunk_size: int = 700  
    chunk_overlap: int = 150

    
    embedding_model: str = "all-MiniLM-L6-v2"
    embedding_batch_size: int = 32
    min_score: float = 0.25  

   
    llm_api_key: str = ""  
    llm_base_url: str = "https://api.groq.com/openai/v1"
    llm_model: str = "openai/gpt-oss-120b"
    llm_timeout_seconds: float = 30.0
    llm_max_output_tokens: int = 2000
    llm_temperature: float = 0.1
    chat_max_context_chars: int = 5000
    chat_expand_top: int = 3  

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def upload_dir(self) -> Path:
        return self.storage_dir / "uploads"

    @property
    def index_dir(self) -> Path:
        return self.storage_dir / "indexes"

    @model_validator(mode="after")
    def _check_chunking(self):
        if not 0 <= self.chunk_overlap < self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be >= 0 and less than CHUNK_SIZE")
        return self


settings = Settings()