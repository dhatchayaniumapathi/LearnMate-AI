"""Application configuration module."""
from pathlib import Path
from typing import List, Union
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "LearnMate AI API"
    VERSION: str = "0.1.0"
    ENVIRONMENT: str = "development"
    DEBUG: Union[bool, str] = True
    API_V1_STR: str = "/api/v1"

    @field_validator("DEBUG", mode="before")
    @classmethod
    def parse_debug(cls, v: Union[bool, str]) -> bool:
        if isinstance(v, bool):
            return v
        if isinstance(v, str):
            return v.strip().lower() in ("true", "1", "yes", "on", "debug")
        return bool(v)

    # Database (Neon PostgreSQL connection string)
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/learnmate"
    DIRECT_DATABASE_URL: Union[str, None] = None
    TEST_DATABASE_URL: Union[str, None] = None
    DATABASE_ECHO: bool = False

    # Security & Tokens
    SECRET_KEY: str = "development-secret-key-replace-in-production-min-32-bytes"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    ALGORITHM: str = "HS256"
    JWT_ISSUER: str = "learnmate-ai"
    JWT_AUDIENCE: str = "learnmate-ai-users"

    # CORS
    CORS_ORIGINS: Union[List[str], str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    @field_validator("CORS_ORIGINS", mode="before")
    @classmethod
    def assemble_cors_origins(cls, v: Union[str, List[str]]) -> List[str]:
        if isinstance(v, str) and not v.startswith("["):
            return [i.strip() for i in v.split(",") if i.strip()]
        elif isinstance(v, (list, str)):
            return v  # type: ignore
        raise ValueError(v)

    # ChromaDB & Vector Store (Stage 2, Process 6)
    CHROMA_PERSIST_DIRECTORY: str = "./chroma_data"
    CHROMA_COLLECTION_NAME: str = "learnmate_documents"

    # Embedding Metadata Configuration (Provider-agnostic)
    EMBEDDING_PROVIDER: str = "gemini"
    EMBEDDING_MODEL: str = "models/gemini-embedding-001"
    EMBEDDING_DIMENSION: int = 768

    @property
    def chroma_persist_path(self) -> Path:
        return Path(self.CHROMA_PERSIST_DIRECTORY).resolve()

    # Document Storage & Uploads (Stage 2)
    UPLOAD_DIR: str = "./uploads"
    MAX_UPLOAD_SIZE_MB: int = 20
    ALLOWED_EXTENSIONS: Union[List[str], str] = ["pdf", "docx", "pptx"]
    MAX_ZIP_ENTRIES: int = 5000
    MAX_ZIP_UNCOMPRESSED_BYTES: int = 100 * 1024 * 1024  # 100 MB
    MAX_ZIP_COMPRESSION_RATIO: float = 100.0

    # Document Chunking (Stage 2, Process 5)
    CHUNK_SIZE_TOKENS: int = 500
    CHUNK_OVERLAP_TOKENS: int = 50
    MIN_CHUNK_SIZE_TOKENS: int = 50

    @field_validator("ALLOWED_EXTENSIONS", mode="before")
    @classmethod
    def assemble_allowed_extensions(cls, v: Union[str, List[str]]) -> List[str]:
        if isinstance(v, str) and not v.startswith("["):
            return [i.strip().lower().lstrip(".") for i in v.split(",") if i.strip()]
        elif isinstance(v, list):
            return [str(i).strip().lower().lstrip(".") for i in v if str(i).strip()]
        return v  # type: ignore

    @property
    def max_upload_size_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    # LLM Providers & AI Assistant (Stage 3 / Phase 5)
    LLM_PROVIDER: str = "gemini"
    GEMINI_API_KEY: str = ""
    ASSISTANT_MODEL: str = "gemini-3.5-flash-lite"
    ASSISTANT_TEMPERATURE: float = 0.2
    ASSISTANT_MAX_OUTPUT_TOKENS: int = 2048
    ASSISTANT_TOP_K: int = 5
    TUTOR_HISTORY_MAX_MESSAGES: int = 10
    TUTOR_HISTORY_MAX_CHARS: int = 8000
    TUTOR_HISTORY_MAX_MESSAGE_CHARS: int = 2000
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    ANTHROPIC_API_KEY: str = ""
    ANTHROPIC_MODEL: str = "claude-3-5-haiku-latest"
    OPENAI_API_KEY: str = ""
    OPENAI_MODEL: str = "gpt-4o-mini"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )


settings = Settings()
