
import os

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_PUBLISHABLE_KEY", "test")
os.environ.setdefault(
    "SUPABASE_JWKS_URL",
    "https://example.supabase.co/auth/v1/.well-known/jwks.json",
)
os.environ.setdefault("GROQ_API_KEY", "test")

from app.llm.embedding_registry import (
    get_embedding_provider,
)


def test_embedding_dimensions():
    provider = get_embedding_provider("groq")
    assert provider.dimensions == 768
