import asyncio
from io import BytesIO

import pytest
from fastapi import HTTPException
from starlette.datastructures import Headers, UploadFile

from app.api.v1 import analysis, rag
from app.core.config import settings
from app.database import supabase
from app.services.request_router import (
    ROUTE_CHAT,
    ROUTE_CSV,
    ROUTE_HISTORY,
    ROUTE_RAG,
    classify_request,
)


USER = {"id": "11111111-1111-1111-1111-111111111111", "access_token": "jwt"}


def run(coroutine):
    return asyncio.run(coroutine)


@pytest.mark.parametrize(
    ("service", "setting"),
    [
        ("rag", "RAG_DAILY_MESSAGE_LIMIT"),
        ("chat", "CHAT_DAILY_MESSAGE_LIMIT"),
        ("csv", "CSV_DAILY_ANALYSIS_LIMIT"),
        ("vision", "VISION_DAILY_ANALYSIS_LIMIT"),
    ],
)
def test_each_service_reserves_its_own_configured_limit(
    service,
    setting,
    monkeypatch,
):
    calls = []

    async def not_unlimited(_user):
        return False

    async def consume_rag(*, user_id, daily_limit):
        calls.append(("rag", user_id, daily_limit))
        return {"allowed": True}

    async def consume_assistant(*, user_id, service, daily_limit):
        calls.append((service, user_id, daily_limit))
        return {"allowed": True}

    monkeypatch.setattr(rag, "is_unlimited_rag_user", not_unlimited)
    monkeypatch.setattr(rag, "consume_rag_message", consume_rag)
    monkeypatch.setattr(rag, "consume_assistant_quota", consume_assistant)
    monkeypatch.setattr(settings, setting, 7)

    assert run(rag.reserve_message(USER, service)) is False
    assert calls == [(service, USER["id"], 7)]


def test_rag_limit_rejection_does_not_consume_other_service_quota(
    monkeypatch,
):
    calls = []

    async def not_unlimited(_user):
        return False

    async def consume_rag(*_args, **_kwargs):
        calls.append("rag")
        return {"allowed": False}

    async def consume_assistant(*_args, **_kwargs):
        calls.append("other")
        return {"allowed": True}

    monkeypatch.setattr(rag, "is_unlimited_rag_user", not_unlimited)
    monkeypatch.setattr(rag, "consume_rag_message", consume_rag)
    monkeypatch.setattr(rag, "consume_assistant_quota", consume_assistant)

    with pytest.raises(HTTPException) as exc:
        run(rag.reserve_message(USER, "rag"))

    assert exc.value.status_code == 429
    assert "RAG messages" in exc.value.detail
    assert calls == ["rag"]


def test_rag_admin_exemption_does_not_bypass_other_service_limits(
    monkeypatch,
):
    calls = []

    async def unlimited_user(_user):
        return True

    async def consume_assistant(*, user_id, service, daily_limit):
        calls.append((service, user_id, daily_limit))
        return {"allowed": True}

    monkeypatch.setattr(rag, "is_unlimited_rag_user", unlimited_user)
    monkeypatch.setattr(rag, "consume_assistant_quota", consume_assistant)

    assert run(rag.reserve_message(USER, "rag")) is True
    assert run(rag.reserve_message(USER, "chat")) is False
    assert calls == [
        ("chat", USER["id"], settings.CHAT_DAILY_MESSAGE_LIMIT)
    ]


def test_quota_rpc_headers_require_the_backend_service_key(monkeypatch):
    monkeypatch.setattr(settings, "SUPABASE_SERVICE_ROLE_KEY", "test-only-key")

    assert supabase.get_service_headers() == {
        "apikey": "test-only-key",
        "Authorization": "Bearer test-only-key",
    }

    monkeypatch.setattr(settings, "SUPABASE_SERVICE_ROLE_KEY", "")
    with pytest.raises(RuntimeError, match="SUPABASE_SERVICE_ROLE_KEY"):
        supabase.get_service_headers()


@pytest.mark.parametrize(
    ("question", "has_csv", "has_documents", "expected"),
    [
        ("Hello there", False, False, ROUTE_CHAT),
        ("What is a transformer?", False, False, ROUTE_CHAT),
        ("What did I ask earlier?", False, False, ROUTE_HISTORY),
        ("Explain my uploaded report", False, False, ROUTE_RAG),
        ("Calculate total sales", True, False, ROUTE_CSV),
        ("Compare these two CSV datasets", True, False, ROUTE_CSV),
        ("Compare the designs described in my report", True, False, ROUTE_RAG),
        ("What about its cost?", False, True, ROUTE_RAG),
    ],
)
def test_request_route_maps_to_the_correct_quota_category(
    question,
    has_csv,
    has_documents,
    expected,
):
    decision = classify_request(
        question,
        has_csv=has_csv,
        has_documents=has_documents,
    )

    category = (
        "rag"
        if decision.route == ROUTE_RAG
        else "csv"
        if decision.route == ROUTE_CSV
        else "chat"
    )

    assert category == {
        ROUTE_RAG: "rag",
        ROUTE_CSV: "csv",
        ROUTE_CHAT: "chat",
        ROUTE_HISTORY: "chat",
    }[expected]


def test_ocr_route_is_exempt_and_visual_route_has_its_own_category():
    from app.services.request_router import ROUTE_OCR, ROUTE_VISION

    assert classify_request(
        "Extract text from this image",
        has_image=True,
    ).route == ROUTE_OCR
    assert classify_request(
        "Explain this chart",
        has_image=True,
    ).route == ROUTE_VISION


def test_ocr_endpoint_does_not_reserve_model_quota(monkeypatch):
    async def unexpected_quota(*_args, **_kwargs):
        raise AssertionError("OCR-only extraction must be quota exempt")

    async def no_history(*_args):
        return None, []

    async def ocr_response(**_kwargs):
        return {"answer": "Extracted text", "route": "ocr"}

    async def no_persist(*_args):
        return None

    monkeypatch.setattr(analysis, "reserve_message", unexpected_quota)
    monkeypatch.setattr(analysis, "load_history", no_history)
    monkeypatch.setattr(analysis, "handle_image", ocr_response)
    monkeypatch.setattr(analysis, "persist_exchange", no_persist)
    file = UploadFile(
        filename="scan.png",
        file=BytesIO(b"image-bytes"),
        headers=Headers({"content-type": "image/png"}),
    )

    response = run(
        analysis.analyze_image(
            file=file,
            question="Extract text from this image",
            conversation_id=None,
            mode="auto",
            current_user=USER,
        )
    )

    assert response["route"] == "ocr"
