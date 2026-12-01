
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):

    # Supabase
    SUPABASE_URL: str
    SUPABASE_PUBLISHABLE_KEY: str
    SUPABASE_JWKS_URL: str

    # General LLM configuration
    LLM_DEFAULT_PROVIDER: str = "groq"
    LLM_FALLBACK_PROVIDERS: str = "gemini,ollama"

    LLM_REQUEST_TIMEOUT: float = 15.0
    LLM_MAX_COMPLETION_TOKENS: int = 1024
    RAG_DAILY_MESSAGE_LIMIT: int = 15
    RAG_UNLIMITED_ADMIN_EMAILS: str = "mdfarial100@gmail.com"
        # CORS
    CORS_ALLOWED_ORIGINS: str = (
        "http://127.0.0.1:5500,"
        "http://localhost:5500,"
        "https://ai-engineering-lab01.vercel.app"
    )

    CORS_ALLOWED_ORIGIN_REGEX: str = (
        r"^https://ai-engineering-lab01-[a-z0-9-]+\.vercel\.app$"
    )

    # Groq
    GROQ_API_KEY: str = ""
    GROQ_MODEL: str = "openai/gpt-oss-120b"
    GROQ_EMBED_MODEL: str = "nomic-embed-text-v1_5"

    # Nomic embeddings
    NOMIC_API_KEY: str = ""
    NOMIC_EMBED_MODEL: str = "nomic-embed-text-v1.5"

    # Gemini
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"

    # Ollama
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    OLLAMA_MODEL: str = "llama3.2:1b"
    OLLAMA_EMBED_MODEL: str = "nomic-embed-text"

    # Legacy compatibility
    LLM_FALLBACK_PROVIDER: str = "ollama"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
