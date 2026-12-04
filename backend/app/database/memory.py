"""
Supabase persistence for assistant memory: conversations, messages and
saved analyses.

Every call uses the signed-in user's JWT, so Postgres row level security
decides what the user can read or write. No service-role key is involved.
"""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import httpx

from app.core.config import settings
from app.database.supabase import get_user_headers


def parse_uuid(value: str | None, field: str = "id") -> str:
    """Return a canonical UUID string or raise ValueError."""

    try:
        return str(uuid.UUID(str(value)))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError(f"Invalid {field}.") from exc


async def _rest(
    method: str,
    table: str,
    access_token: str,
    *,
    params: dict | None = None,
    json: Any = None,
    return_rows: bool = True,
    timeout: float = 15.0,
) -> list[dict]:

    headers = {
        **get_user_headers(access_token),
        "Accept": "application/json",
    }

    if json is not None:
        headers["Content-Type"] = "application/json"

    if return_rows and method in {"POST", "PATCH"}:
        headers["Prefer"] = "return=representation"

    async with httpx.AsyncClient(timeout=timeout) as client:
        response = await client.request(
            method,
            f"{settings.SUPABASE_URL}/rest/v1/{table}",
            headers=headers,
            params=params,
            json=json,
        )
        response.raise_for_status()

        if not return_rows or not response.content:
            return []

        data = response.json()

    return data if isinstance(data, list) else [data]


# ----------------------------------------------------------------------
# Conversations
# ----------------------------------------------------------------------

def make_title(text: str, limit: int = 60) -> str:
    title = " ".join(str(text or "").split())

    if not title:
        return "New conversation"

    return title if len(title) <= limit else title[: limit - 1].rstrip() + "…"


async def create_conversation(
    access_token: str,
    owner_id: str,
    title: str,
) -> dict:
    rows = await _rest(
        "POST",
        "conversations",
        access_token,
        json={"owner_id": owner_id, "title": make_title(title)},
    )

    if not rows:
        raise RuntimeError("Conversation was not created.")

    return rows[0]


async def get_conversation(
    access_token: str,
    conversation_id: str,
) -> dict | None:
    rows = await _rest(
        "GET",
        "conversations",
        access_token,
        params={
            "select": "id,title,created_at,updated_at",
            "id": f"eq.{parse_uuid(conversation_id, 'conversation_id')}",
            "limit": "1",
        },
    )

    return rows[0] if rows else None


async def list_conversations(
    access_token: str,
    limit: int = 30,
) -> list[dict]:
    return await _rest(
        "GET",
        "conversations",
        access_token,
        params={
            "select": "id,title,created_at,updated_at",
            "order": "updated_at.desc",
            "limit": str(max(1, min(limit, 100))),
        },
    )


async def touch_conversation(
    access_token: str,
    conversation_id: str,
) -> None:
    await _rest(
        "PATCH",
        "conversations",
        access_token,
        params={"id": f"eq.{parse_uuid(conversation_id, 'conversation_id')}"},
        json={"updated_at": datetime.now(timezone.utc).isoformat()},
        return_rows=False,
    )


async def delete_conversation(
    access_token: str,
    conversation_id: str,
) -> None:
    await _rest(
        "DELETE",
        "conversations",
        access_token,
        params={"id": f"eq.{parse_uuid(conversation_id, 'conversation_id')}"},
        return_rows=False,
    )


# ----------------------------------------------------------------------
# Messages
# ----------------------------------------------------------------------

def stamp_messages(
    messages: list[dict],
    start: datetime | None = None,
) -> list[dict]:
    """
    Give each message its own increasing created_at.

    One bulk INSERT would otherwise store identical now() timestamps and
    the order of the user turn and the reply would be undefined.
    """

    base = start or datetime.now(timezone.utc)

    return [
        {
            **message,
            "created_at": (base + timedelta(milliseconds=index)).isoformat(),
        }
        for index, message in enumerate(messages)
    ]


async def add_messages(
    access_token: str,
    owner_id: str,
    conversation_id: str,
    messages: list[dict],
) -> None:
    """messages: [{"role", "content", "route"?, "metadata"?}, ...]"""

    conversation_id = parse_uuid(conversation_id, "conversation_id")

    rows = [
        {
            "conversation_id": conversation_id,
            "owner_id": owner_id,
            "role": message["role"],
            "content": str(message["content"])[:20000],
            "route": message.get("route"),
            "metadata": message.get("metadata") or {},
        }
        for message in messages
        if str(message.get("content") or "").strip()
    ]

    if not rows:
        return

    await _rest(
        "POST",
        "conversation_messages",
        access_token,
        json=stamp_messages(rows),
        return_rows=False,
    )

    await touch_conversation(access_token, conversation_id)


async def get_recent_messages(
    access_token: str,
    conversation_id: str,
    limit: int = 12,
) -> list[dict]:
    """The latest `limit` messages, oldest first."""

    rows = await _rest(
        "GET",
        "conversation_messages",
        access_token,
        params={
            "select": "role,content,route,created_at",
            "conversation_id": (
                f"eq.{parse_uuid(conversation_id, 'conversation_id')}"
            ),
            "order": "created_at.desc",
            "limit": str(max(1, min(limit, 100))),
        },
    )

    return list(reversed(rows))


async def list_messages(
    access_token: str,
    conversation_id: str,
    limit: int = 200,
) -> list[dict]:
    return await _rest(
        "GET",
        "conversation_messages",
        access_token,
        params={
            "select": "id,role,content,route,metadata,created_at",
            "conversation_id": (
                f"eq.{parse_uuid(conversation_id, 'conversation_id')}"
            ),
            "order": "created_at.asc",
            "limit": str(max(1, min(limit, 500))),
        },
    )


# ----------------------------------------------------------------------
# Saved analyses
# ----------------------------------------------------------------------

async def save_analysis(
    access_token: str,
    owner_id: str,
    *,
    kind: str,
    title: str,
    result: dict,
    question: str | None = None,
    conversation_id: str | None = None,
    document_id: str | None = None,
) -> dict:
    payload = {
        "owner_id": owner_id,
        "kind": kind,
        "title": make_title(title, 200),
        "question": question,
        "result": result,
        "conversation_id": (
            parse_uuid(conversation_id, "conversation_id")
            if conversation_id
            else None
        ),
        "document_id": (
            parse_uuid(document_id, "document_id")
            if document_id
            else None
        ),
    }

    rows = await _rest(
        "POST",
        "saved_analyses",
        access_token,
        json=payload,
    )

    if not rows:
        raise RuntimeError("Analysis was not saved.")

    return rows[0]


async def list_analyses(
    access_token: str,
    limit: int = 50,
) -> list[dict]:
    return await _rest(
        "GET",
        "saved_analyses",
        access_token,
        params={
            "select": (
                "id,kind,title,question,conversation_id,"
                "document_id,created_at"
            ),
            "order": "created_at.desc",
            "limit": str(max(1, min(limit, 100))),
        },
    )


async def get_analysis(
    access_token: str,
    analysis_id: str,
) -> dict | None:
    rows = await _rest(
        "GET",
        "saved_analyses",
        access_token,
        params={
            "select": "*",
            "id": f"eq.{parse_uuid(analysis_id, 'analysis_id')}",
            "limit": "1",
        },
    )

    return rows[0] if rows else None


async def delete_analysis(
    access_token: str,
    analysis_id: str,
) -> None:
    await _rest(
        "DELETE",
        "saved_analyses",
        access_token,
        params={"id": f"eq.{parse_uuid(analysis_id, 'analysis_id')}"},
        return_rows=False,
    )
