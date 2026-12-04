import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.database import memory


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/conversations",
    tags=["Conversations"],
)


def _error(exc: Exception) -> HTTPException:
    if isinstance(exc, ValueError):
        return HTTPException(status_code=422, detail=str(exc))

    if isinstance(exc, httpx.HTTPStatusError) and (
        exc.response.status_code == 404
    ):
        return HTTPException(
            status_code=503,
            detail=(
                "Conversation history is not set up yet. "
                "Run the assistant memory migration."
            ),
        )

    logger.exception("Conversation storage failed")

    return HTTPException(
        status_code=503,
        detail="Conversation history is temporarily unavailable.",
    )


def _require_memory() -> None:
    if not settings.ASSISTANT_MEMORY_ENABLED:
        raise HTTPException(
            status_code=503,
            detail="Conversation history is turned off.",
        )


@router.get("")
async def list_conversations(
    current_user: dict = Depends(get_current_user),
):
    _require_memory()

    try:
        return {
            "conversations": await memory.list_conversations(
                current_user["access_token"]
            )
        }
    except Exception as exc:
        raise _error(exc) from exc


@router.get("/{conversation_id}/messages")
async def get_conversation_messages(
    conversation_id: str,
    current_user: dict = Depends(get_current_user),
):
    _require_memory()
    token = current_user["access_token"]

    try:
        conversation = await memory.get_conversation(token, conversation_id)

        if not conversation:
            raise HTTPException(
                status_code=404,
                detail="Conversation not found.",
            )

        return {
            "conversation": conversation,
            "messages": await memory.list_messages(token, conversation_id),
        }
    except HTTPException:
        raise
    except Exception as exc:
        raise _error(exc) from exc


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: str,
    current_user: dict = Depends(get_current_user),
):
    _require_memory()

    try:
        await memory.delete_conversation(
            current_user["access_token"], conversation_id
        )
    except Exception as exc:
        raise _error(exc) from exc
