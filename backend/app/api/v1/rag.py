
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.database.supabase import (
    consume_assistant_quota,
    consume_rag_message,
    release_assistant_quota,
    get_rag_usage,
    get_user_profile,
    release_rag_message,
)
from app.services.assistant_service import (
    handle_message,
    prepare_message,
)
from app.services.request_router import (
    ROUTE_CHAT,
    ROUTE_CSV,
    ROUTE_HISTORY,
    ROUTE_RAG,
)


logger = logging.getLogger(__name__)

QUOTA_SETTINGS = {
    "rag": ("RAG_DAILY_MESSAGE_LIMIT", "RAG messages"),
    "chat": ("CHAT_DAILY_MESSAGE_LIMIT", "chat messages"),
    "csv": ("CSV_DAILY_ANALYSIS_LIMIT", "CSV analyses"),
    "vision": ("VISION_DAILY_ANALYSIS_LIMIT", "visual analyses"),
}

router = APIRouter(prefix="/rag", tags=["RAG"])


class RAGRequest(BaseModel):
    question: str = Field(min_length=2, max_length=4000)
    document_id: str | None = None
    conversation_id: str | None = None
    top_k: int = Field(default=5, ge=1, le=10)
    debug: bool = False


async def is_unlimited_rag_user(current_user: dict) -> bool:
    email = str(current_user.get("email") or "").strip().lower()
    unlimited_emails = {
        item.strip().lower()
        for item in settings.RAG_UNLIMITED_ADMIN_EMAILS.split(",")
        if item.strip()
    }

    if email in unlimited_emails:
        return True

    try:
        profiles = await get_user_profile(
            current_user["access_token"]
        )
    except Exception:
        logger.exception("Could not verify RAG administrator role")
        return False

    return bool(
        profiles
        and str(profiles[0].get("role") or "").lower() == "admin"
    )


async def reserve_message(
    current_user: dict,
    service: str = "rag",
) -> bool:
    """
    Count one message against the user's daily limit.

    Returns True when the user is unlimited (nothing was reserved).
    Raises 429 at the limit and 503 if the usage service is down. Shared
    by every endpoint that uses the daily message allowance.
    """

    if service not in QUOTA_SETTINGS:
        raise ValueError(f"Unsupported quota service: {service}")

    setting_name, service_label = QUOTA_SETTINGS[service]
    daily_limit = max(1, int(getattr(settings, setting_name)))

    unlimited = (
        await is_unlimited_rag_user(current_user)
        if service == "rag"
        else False
    )

    if unlimited:
        return True

    try:
        if service == "rag":
            quota = await consume_rag_message(
                user_id=current_user["id"],
                daily_limit=daily_limit,
            )
        else:
            quota = await consume_assistant_quota(
                user_id=current_user["id"],
                service=service,
                daily_limit=daily_limit,
            )
    except Exception:
        logger.exception("%s quota check failed", service)
        raise HTTPException(
            status_code=503,
            detail=f"{service_label} quota service is temporarily unavailable.",
        )

    if not quota["allowed"]:
        raise HTTPException(
            status_code=429,
            detail=(
                f"You have reached today's limit of "
                f"{daily_limit} {service_label}. Try again after 00:00 UTC."
            ),
            headers={"Retry-After": "86400"},
        )

    return False


async def release_message(
    current_user: dict,
    unlimited: bool,
    service: str = "rag",
) -> None:
    """Give a reserved message back after a failed request."""

    if unlimited:
        return

    try:
        if service == "rag":
            await release_rag_message(current_user["id"])
        elif service in QUOTA_SETTINGS:
            await release_assistant_quota(
                current_user["id"],
                service,
            )
        else:
            raise ValueError(f"Unsupported quota service: {service}")
    except Exception:
        logger.exception("Failed to release reserved %s quota", service)


@router.post("/ask")
async def ask_rag(
    request: RAGRequest,
    current_user: dict = Depends(get_current_user),
):
    try:
        prepared = await prepare_message(
            question=request.question,
            access_token=current_user["access_token"],
            document_id=request.document_id,
            conversation_id=request.conversation_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    quota_service = {
        ROUTE_CHAT: "chat",
        ROUTE_HISTORY: "chat",
        ROUTE_CSV: "csv",
        ROUTE_RAG: "rag",
    }[prepared.decision.route]
    unlimited = await reserve_message(current_user, quota_service)

    try:
        # Routes the message (chat, history, CSV, documents), keeps the
        # conversation, and returns every field the RAG service returns.
        return await handle_message(
            question=request.question,
            current_user=current_user,
            document_id=request.document_id,
            top_k=request.top_k,
            include_debug=request.debug,
            conversation_id=request.conversation_id,
            prepared=prepared,
        )

    except ValueError as exc:
        await release_message(current_user, unlimited, quota_service)
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc

    except HTTPException:
        await release_message(current_user, unlimited, quota_service)
        raise

    except Exception:
        await release_message(current_user, unlimited, quota_service)
        logger.exception("RAG answer generation failed")

        raise HTTPException(
            status_code=500,
            detail="RAG answer generation failed.",
        )


@router.get("/usage")
async def rag_usage(
    current_user: dict = Depends(get_current_user),
):
    daily_limit = max(
        1,
        int(settings.RAG_DAILY_MESSAGE_LIMIT),
    )

    if await is_unlimited_rag_user(current_user):
        return {
            "allowed": True,
            "used": 0,
            "remaining": None,
            "daily_limit": None,
            "usage_date": None,
            "reset_at": None,
            "unlimited": True,
        }

    try:
        usage = await get_rag_usage(
            user_id=current_user["id"],
            daily_limit=daily_limit,
        )
        usage["unlimited"] = False
        return usage
    except Exception:
        logger.exception("RAG usage retrieval failed")
        raise HTTPException(
            status_code=503,
            detail="RAG usage service is temporarily unavailable.",
        )
