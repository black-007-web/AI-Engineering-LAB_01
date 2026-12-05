
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):

    # Supabase
    SUPABASE_URL: str
    SUPABASE_PUBLISHABLE_KEY: str
    SUPABASE_JWKS_URL: str
    SUPABASE_SERVICE_ROLE_KEY: str = ""

    # General LLM configuration
    LLM_DEFAULT_PROVIDER: str = "groq"
    LLM_FALLBACK_PROVIDERS: str = "ollama"

    LLM_REQUEST_TIMEOUT: float = 15.0
    LLM_MAX_COMPLETION_TOKENS: int = 1024
    RAG_DAILY_MESSAGE_LIMIT: int = 15
    CHAT_DAILY_MESSAGE_LIMIT: int = 30
    CSV_DAILY_ANALYSIS_LIMIT: int = 15
    VISION_DAILY_ANALYSIS_LIMIT: int = 10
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
    # Lower-cost Groq model for simple tasks (provider name "groq_light").
    GROQ_LIGHT_MODEL: str = "openai/gpt-oss-20b"
    GROQ_EMBED_MODEL: str = "nomic-embed-text-v1_5"

    # Nomic embeddings
    NOMIC_API_KEY: str = ""
    NOMIC_EMBED_MODEL: str = "nomic-embed-text-v1.5"

    # Gemini
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-2.5-flash"
    # Visual specialist (provider name "gemini_vision"): complex diagrams,
    # charts, scanned documents and visual question answering.
    # Stable multimodal model; override via the GEMINI_VISION_MODEL environment variable.
    GEMINI_VISION_MODEL: str = "gemini-3.6-flash"
    GEMINI_VISION_TIMEOUT: float = 60.0
    # Upper bound for a single image/PDF sent to the vision model.
    VISION_MAX_INPUT_MB: int = 10

    # Assistant memory (conversation history + saved analyses in Supabase).
    # Persistence is best-effort: a storage failure never blocks an answer.
    ASSISTANT_MEMORY_ENABLED: bool = True
    # Number of earlier messages given to the model for follow-ups.
    CONVERSATION_HISTORY_LIMIT: int = 12

    # CSV intelligence
    # Output budget for the analysis planner. Reasoning models spend part of
    # it on thinking, and a multi-metric plan is long JSON, so the general
    # chat limit would cut plans off.
    CSV_PLANNER_MAX_TOKENS: int = Field(default=4096, ge=512, le=16000)
    # Spreadsheet answers are the exact table plus a one-line takeaway built
    # in code (no extra LLM call, no repeated numbers). Set true to have the
    # LLM write a longer explanation instead.
    CSV_LLM_EXPLAIN: bool = False
    CSV_MAX_ROWS: int = Field(default=200_000, ge=1, le=1_000_000)
    CSV_MAX_RESULT_ROWS: int = Field(default=1_000, ge=1, le=10_000)
    CSV_MAX_FILTERS: int = Field(default=12, ge=1, le=64)
    CSV_MAX_GROUP_BY: int = Field(default=4, ge=1, le=8)
    CSV_MAX_METRICS: int = Field(default=12, ge=1, le=64)
    CSV_MAX_DERIVED_METRICS: int = Field(default=8, ge=0, le=32)
    CSV_MAX_TABLE_COLUMNS: int = Field(default=20, ge=1, le=100)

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
