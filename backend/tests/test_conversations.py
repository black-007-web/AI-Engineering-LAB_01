import asyncio

import pytest
from fastapi import HTTPException

from app.api.v1 import conversations
from app.database import memory
from app.services import assistant_service


USER = {
    "id": "11111111-1111-1111-1111-111111111111",
    "access_token": "user-jwt",
}
CONVERSATION_ID = "22222222-2222-2222-2222-222222222222"


def run(coroutine):
    return asyncio.run(coroutine)


def test_conversation_messages_are_not_read_when_not_owned(monkeypatch):
    calls = []

    async def get_conversation(token, conversation_id):
        calls.append(("get", token, conversation_id))
        return None

    async def list_messages(*_args):
        raise AssertionError("Messages must not be fetched for an unowned ID")

    monkeypatch.setattr(memory, "get_conversation", get_conversation)
    monkeypatch.setattr(memory, "list_messages", list_messages)

    with pytest.raises(HTTPException) as exc:
        run(
            conversations.get_conversation_messages(
                CONVERSATION_ID,
                USER,
            )
        )

    assert exc.value.status_code == 404
    assert calls == [("get", USER["access_token"], CONVERSATION_ID)]


def test_conversation_reopen_returns_messages_only_after_owner_check(
    monkeypatch,
):
    calls = []

    async def get_conversation(token, conversation_id):
        calls.append(("get", token, conversation_id))
        return {"id": conversation_id, "title": "Earlier work"}

    async def list_messages(token, conversation_id):
        calls.append(("messages", token, conversation_id))
        return [{"role": "user", "content": "Hello"}]

    monkeypatch.setattr(memory, "get_conversation", get_conversation)
    monkeypatch.setattr(memory, "list_messages", list_messages)

    response = run(
        conversations.get_conversation_messages(
            CONVERSATION_ID,
            USER,
        )
    )

    assert response["conversation"]["title"] == "Earlier work"
    assert response["messages"] == [{"role": "user", "content": "Hello"}]
    assert [call[0] for call in calls] == ["get", "messages"]
    assert all(call[1] == USER["access_token"] for call in calls)


def test_history_listing_uses_the_authenticated_users_token(monkeypatch):
    calls = []

    async def list_conversations(token):
        calls.append(token)
        return [{"id": CONVERSATION_ID, "title": "Earlier work"}]

    monkeypatch.setattr(memory, "list_conversations", list_conversations)

    response = run(conversations.list_conversations(USER))

    assert response["conversations"][0]["id"] == CONVERSATION_ID
    assert calls == [USER["access_token"]]


def test_refresh_history_restores_route_context_for_followups(monkeypatch):
    async def get_conversation(_token, conversation_id):
        return {"id": conversation_id}

    async def get_recent_messages(_token, _conversation_id, _limit):
        return [
            {"role": "user", "content": "Explain my uploaded report", "route": "rag"},
            {"role": "assistant", "content": "It covers costs [S1].", "route": "rag"},
        ]

    monkeypatch.setattr(memory, "get_conversation", get_conversation)
    monkeypatch.setattr(memory, "get_recent_messages", get_recent_messages)

    conversation_id, history = run(
        assistant_service.load_history(
            USER["access_token"],
            CONVERSATION_ID,
        )
    )

    assert conversation_id == CONVERSATION_ID
    assert history[0]["route"] == "rag"
    assert history[1]["route"] == "rag"
    assert "[S1]" not in history[1]["content"]
