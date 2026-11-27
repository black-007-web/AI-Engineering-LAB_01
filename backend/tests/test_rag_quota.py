import asyncio
import os

os.environ.setdefault("SUPABASE_URL", "https://example.supabase.co")
os.environ.setdefault("SUPABASE_PUBLISHABLE_KEY", "test")
os.environ.setdefault(
    "SUPABASE_JWKS_URL",
    "https://example.supabase.co/auth/v1/.well-known/jwks.json",
)
os.environ.setdefault("GROQ_API_KEY", "test")
os.environ.setdefault(
    "RAG_UNLIMITED_ADMIN_EMAILS",
    "mdfarial100@gmail.com",
)

from app.api.v1 import rag


def test_configured_admin_email_is_unlimited():
    current_user = {
        "email": "MDFarial100@gmail.com",
        "access_token": "test",
    }

    assert asyncio.run(
        rag.is_unlimited_rag_user(current_user)
    )


def test_admin_profile_role_is_unlimited(monkeypatch):
    async def fake_profile(_access_token):
        return [{"role": "admin"}]

    monkeypatch.setattr(rag, "get_user_profile", fake_profile)

    current_user = {
        "email": "someone@example.com",
        "access_token": "test",
    }

    assert asyncio.run(
        rag.is_unlimited_rag_user(current_user)
    )


def test_regular_user_is_not_unlimited(monkeypatch):
    async def fake_profile(_access_token):
        return [{"role": "user"}]

    monkeypatch.setattr(rag, "get_user_profile", fake_profile)

    current_user = {
        "email": "someone@example.com",
        "access_token": "test",
    }

    assert not asyncio.run(
        rag.is_unlimited_rag_user(current_user)
    )
