
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.database.supabase import (
    consume_rag_message,
    get_rag_usage,
    get_user_profile,
    release_rag_message,
)
from app.services.rag_service import answer_question


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/rag", tags=["RAG"])


class RAGRequest(BaseModel):
    question: str = Field(min_length=2, max_length=4000)
    document_id: str | None = None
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


@router.post("/ask")
async def ask_rag(
    request: RAGRequest,
    current_user: dict = Depends(get_current_user),
):
    daily_limit = max(
        1,
        int(settings.RAG_DAILY_MESSAGE_LIMIT),
    )

    unlimited = await is_unlimited_rag_user(current_user)

    if not unlimited:
        try:
            quota = await consume_rag_message(
                access_token=current_user["access_token"],
                daily_limit=daily_limit,
            )
        except Exception:
            logger.exception("RAG quota check failed")
            raise HTTPException(
                status_code=503,
                detail="RAG usage service is temporarily unavailable.",
            )

        if not quota["allowed"]:
            raise HTTPException(
                status_code=429,
                detail=(
                    f"You have reached today's limit of "
                    f"{daily_limit} RAG messages. Try again after 00:00 UTC."
                ),
                headers={"Retry-After": "86400"},
            )

    try:
        result = await answer_question(
            question=request.question,
            access_token=current_user["access_token"],
            top_k=request.top_k,
            document_id=request.document_id,
            include_debug=request.debug,
        )

        # Preserve every field returned by the RAG service.
        return result

    except HTTPException:
        if not unlimited:
            try:
                await release_rag_message(current_user["access_token"])
            except Exception:
                logger.exception("Failed to release reserved RAG message")
        raise

    except Exception:
        if not unlimited:
            try:
                await release_rag_message(current_user["access_token"])
            except Exception:
                logger.exception("Failed to release reserved RAG message")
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
            access_token=current_user["access_token"],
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
