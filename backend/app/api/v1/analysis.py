import json
import logging
import time
from typing import Literal

import httpx
from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
)
from pydantic import BaseModel, Field, field_validator

from app.api.v1.rag import release_message, reserve_message
from app.auth.dependencies import get_current_user
from app.core.config import settings
from app.database import memory
from app.services.assistant_service import (
    csv_response,
    load_history,
    persist_exchange,
)
from app.services.csv_analysis import CsvAnalysisError
from app.services.csv_service import analyze_csv
from app.services.file_validation import MAX_FILE_SIZE
from app.services.request_router import ROUTE_OCR, classify_request
from app.services.vision_service import handle_image


logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/v1/analysis",
    tags=["Analysis"],
)

MAX_SAVED_RESULT_BYTES = 200_000


# ----------------------------------------------------------------------
# Images and scanned documents
# ----------------------------------------------------------------------

@router.post("/image")
async def analyze_image(
    file: UploadFile = File(...),
    question: str = Form(default="", max_length=4000),
    conversation_id: str | None = Form(default=None),
    mode: Literal["auto", "ocr", "vision"] = Form(default="auto"),
    current_user: dict = Depends(get_current_user),
):
    """
    Attach an image or PDF to the conversation.

    "Extract the text" uses Tesseract and needs no model, so it does not
    use the daily message allowance. Visual questions use Gemini and do.
    """

    content = await file.read(MAX_FILE_SIZE + 1)
    question = question.strip()

    if mode == "auto":
        route = classify_request(question, has_image=True).route
    elif mode == "ocr":
        route = ROUTE_OCR
    else:
        route = "vision"

    token = current_user["access_token"]

    try:
        conversation_id, _history = await load_history(
            token, conversation_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    uses_model = route != ROUTE_OCR
    unlimited = (
        await reserve_message(current_user, "vision")
        if uses_model
        else True
    )

    try:
        response = await handle_image(
            question=question,
            filename=file.filename or "",
            mime_type=file.content_type or "",
            content=content,
            mode=mode,
        )

    except ValueError as exc:
        await release_message(current_user, unlimited, "vision")
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    except RuntimeError as exc:
        await release_message(current_user, unlimited, "vision")
        raise HTTPException(status_code=503, detail=str(exc)) from exc

    except Exception:
        await release_message(current_user, unlimited, "vision")
        logger.exception("Image analysis failed")
        raise HTTPException(
            status_code=500,
            detail="Image analysis failed.",
        )

    label = question or "Image attached"
    response["conversation_id"] = await persist_exchange(
        token,
        current_user["id"],
        conversation_id,
        f"{label} ({file.filename})" if file.filename else label,
        response,
    )

    return response


# ----------------------------------------------------------------------
# CSV
# ----------------------------------------------------------------------

class CsvRequest(BaseModel):
    question: str = Field(min_length=2, max_length=4000)
    document_ids: list[str] | None = Field(default=None, max_length=2)
    conversation_id: str | None = None


@router.post("/csv")
async def analyze_csv_endpoint(
    request: CsvRequest,
    current_user: dict = Depends(get_current_user),
):
    """Exact CSV calculation (Pandas) explained by the LLM."""

    token = current_user["access_token"]

    try:
        conversation_id, _history = await load_history(
            token, request.conversation_id
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    unlimited = await reserve_message(current_user, "csv")
    start = time.perf_counter()

    try:
        outcome = await analyze_csv(
            request.question,
            token,
            document_ids=request.document_ids,
        )

    except (CsvAnalysisError, ValueError) as exc:
        await release_message(current_user, unlimited, "csv")
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    except RuntimeError as exc:
        await release_message(current_user, unlimited, "csv")
        logger.exception("CSV analysis failed")
        raise HTTPException(
            status_code=503,
            detail="The analysis service is temporarily unavailable.",
        ) from exc

    except Exception:
        await release_message(current_user, unlimited, "csv")
        logger.exception("CSV analysis failed")
        raise HTTPException(
            status_code=500,
            detail="CSV analysis failed.",
        )

    response = csv_response(
        outcome, round((time.perf_counter() - start) * 1000)
    )

    response["conversation_id"] = await persist_exchange(
        token,
        current_user["id"],
        conversation_id,
        request.question,
        response,
    )

    return response


# ----------------------------------------------------------------------
# Saved analyses
# ----------------------------------------------------------------------

class SaveAnalysisRequest(BaseModel):
    kind: Literal["csv", "vision", "ocr", "chat", "rag"]
    title: str = Field(min_length=1, max_length=200)
    question: str | None = Field(default=None, max_length=4000)
    result: dict
    conversation_id: str | None = None
    document_id: str | None = None

    @field_validator("result")
    @classmethod
    def result_must_be_small(cls, value: dict) -> dict:
        if len(json.dumps(value, default=str)) > MAX_SAVED_RESULT_BYTES:
            raise ValueError("The analysis result is too large to save.")

        return value


def _storage_error(exc: Exception) -> HTTPException:
    """Map a Supabase failure to a safe client error."""

    if isinstance(exc, ValueError):
        return HTTPException(status_code=422, detail=str(exc))

    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code

        if status in (401, 403):
            return HTTPException(
                status_code=403,
                detail="You don't have access to that item.",
            )

        if status in (400, 409):
            return HTTPException(
                status_code=400,
                detail="The linked conversation or document was not found.",
            )

        if status == 404:
            return HTTPException(
                status_code=503,
                detail=(
                    "Saved analyses are not set up yet. "
                    "Run the assistant memory migration."
                ),
            )

    logger.exception("Saved analysis storage failed")

    return HTTPException(
        status_code=503,
        detail="Saved analyses are temporarily unavailable.",
    )


def _require_memory() -> None:
    if not settings.ASSISTANT_MEMORY_ENABLED:
        raise HTTPException(
            status_code=503,
            detail="Saved analyses are turned off.",
        )


@router.post("/saved", status_code=201)
async def save_analysis(
    request: SaveAnalysisRequest,
    current_user: dict = Depends(get_current_user),
):
    _require_memory()

    try:
        saved = await memory.save_analysis(
            current_user["access_token"],
            current_user["id"],
            kind=request.kind,
            title=request.title,
            question=request.question,
            result=request.result,
            conversation_id=request.conversation_id,
            document_id=request.document_id,
        )
    except Exception as exc:
        raise _storage_error(exc) from exc

    return {
        "id": saved["id"],
        "title": saved["title"],
        "kind": saved["kind"],
        "created_at": saved["created_at"],
    }


@router.get("/saved")
async def list_saved_analyses(
    current_user: dict = Depends(get_current_user),
):
    _require_memory()

    try:
        return {
            "analyses": await memory.list_analyses(
                current_user["access_token"]
            )
        }
    except Exception as exc:
        raise _storage_error(exc) from exc


@router.get("/saved/{analysis_id}")
async def get_saved_analysis(
    analysis_id: str,
    current_user: dict = Depends(get_current_user),
):
    _require_memory()

    try:
        analysis = await memory.get_analysis(
            current_user["access_token"], analysis_id
        )
    except Exception as exc:
        raise _storage_error(exc) from exc

    if not analysis:
        raise HTTPException(status_code=404, detail="Analysis not found.")

    return analysis


@router.delete("/saved/{analysis_id}", status_code=204)
async def delete_saved_analysis(
    analysis_id: str,
    current_user: dict = Depends(get_current_user),
):
    _require_memory()

    try:
        await memory.delete_analysis(
            current_user["access_token"], analysis_id
        )
    except Exception as exc:
        raise _storage_error(exc) from exc
