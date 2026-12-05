"""
The K7X intelligence router: one entry point for a chat message.

    classify  ->  chat | history | csv | rag
    answer    ->  Groq / Pandas + Groq / Nomic retrieval + Groq
    remember  ->  best-effort persistence in Supabase

Memory is best-effort: a storage problem is logged and never stops the
user from getting an answer.
"""

import logging
import time
from dataclasses import dataclass
from typing import Any

from app.core.config import settings
from app.database import memory
from app.services.conversation_service import (
    answer_chat,
    base_response,
    clean_history,
)
from app.services.csv_analysis import CsvAnalysisError, CsvPlanningError
from app.services.csv_service import analyze_csv
from app.services.document_service import (
    get_document_file_info,
    list_ready_spreadsheet_documents,
)
from app.services.rag_service import answer_question
from app.services.request_router import (
    ROUTE_CHAT,
    ROUTE_CSV,
    ROUTE_HISTORY,
    ROUTE_RAG,
    RouteDecision,
    classify_request,
    looks_like_calculation,
)


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PreparedMessage:
    conversation_id: str | None
    history: list[dict]
    decision: RouteDecision


# ----------------------------------------------------------------------
# Memory
# ----------------------------------------------------------------------

async def load_history(
    access_token: str,
    conversation_id: str | None,
) -> tuple[str | None, list[dict]]:
    """
    Returns (usable conversation_id, history for the model).

    A malformed id raises ValueError. An id the user does not own (or that
    no longer exists) is treated as "start a new conversation".
    """

    if not settings.ASSISTANT_MEMORY_ENABLED or not conversation_id:
        return None, []

    conversation_id = memory.parse_uuid(conversation_id, "conversation_id")

    try:
        if not await memory.get_conversation(access_token, conversation_id):
            return None, []

        rows = await memory.get_recent_messages(
            access_token,
            conversation_id,
            settings.CONVERSATION_HISTORY_LIMIT,
        )

        history = clean_history(rows)

        return conversation_id, history

    except Exception:
        logger.exception("Could not load conversation history")
        return None, []


async def persist_exchange(
    access_token: str,
    user_id: str,
    conversation_id: str | None,
    question: str,
    response: dict,
) -> str | None:
    """Save the user turn and the reply. Returns the conversation id."""

    if not settings.ASSISTANT_MEMORY_ENABLED:
        return None

    try:
        if not conversation_id:
            conversation = await memory.create_conversation(
                access_token, user_id, question
            )
            conversation_id = conversation["id"]

        metadata: dict[str, Any] = {
            "provider": response.get("provider"),
            "model": response.get("model"),
        }

        if response.get("analysis"):
            metadata["analysis"] = response["analysis"]

        await memory.add_messages(
            access_token,
            user_id,
            conversation_id,
            [
                {
                    "role": "user",
                    "content": question,
                    "route": response.get("route"),
                },
                {
                    "role": "assistant",
                    "content": response.get("answer") or "",
                    "route": response.get("route"),
                    "metadata": metadata,
                },
            ],
        )

        return conversation_id

    except Exception:
        logger.exception("Could not save the conversation")
        return conversation_id


# ----------------------------------------------------------------------
# Routing
# ----------------------------------------------------------------------

async def _has_csv(
    access_token: str,
    question: str,
    document_id: str | None,
) -> bool:
    """Is this a calculation question that has a spreadsheet to run against?"""

    try:
        if document_id:
            info = await get_document_file_info(document_id, access_token)

            return bool(
                info
                and str(info.get("original_filename") or "")
                .lower()
                .endswith((".csv", ".xlsx"))
            )

        if looks_like_calculation(question):
            return bool(
                await list_ready_spreadsheet_documents(access_token, 1)
            )

    except Exception:
        logger.exception("CSV lookup failed; continuing without CSV")

    return False


async def prepare_message(
    question: str,
    access_token: str,
    document_id: str | None = None,
    conversation_id: str | None = None,
) -> PreparedMessage:
    """Load context and decide the request route before quota reservation."""

    conversation_id, history = await load_history(
        access_token, conversation_id
    )
    has_csv = await _has_csv(access_token, question, document_id)
    has_document_context = bool(
        document_id
        or any(turn.get("route") == ROUTE_RAG for turn in history)
    )
    decision = classify_request(
        question,
        has_csv=has_csv,
        has_documents=has_document_context,
    )

    return PreparedMessage(
        conversation_id=conversation_id,
        history=history,
        decision=decision,
    )


def csv_response(outcome: dict, latency_ms: int) -> dict:
    result = outcome["result"]

    return base_response(
        answer=outcome["answer"],
        llm=outcome["llm"],
        route=ROUTE_CSV,
        latency_ms=latency_ms,
        analysis={
            "kind": "csv",
            "datasets": outcome["datasets"],
            "result": result,
            "explained_by_llm": outcome["explained_by_llm"],
        },
    )


async def handle_message(
    question: str,
    current_user: dict,
    document_id: str | None = None,
    top_k: int = 5,
    include_debug: bool = False,
    conversation_id: str | None = None,
    prepared: PreparedMessage | None = None,
) -> dict:
    """Answer one chat message and remember the exchange."""

    token = current_user["access_token"]
    user_id = current_user["id"]
    start = time.perf_counter()

    prepared = prepared or await prepare_message(
        question=question,
        access_token=token,
        document_id=document_id,
        conversation_id=conversation_id,
    )
    conversation_id = prepared.conversation_id
    history = prepared.history
    decision = prepared.decision
    route = decision.route
    response: dict | None = None
    planning_message: str | None = None

    if route == ROUTE_CSV:
        try:
            outcome = await analyze_csv(
                question,
                token,
                document_ids=[document_id] if document_id else None,
            )

            response = csv_response(
                outcome, round((time.perf_counter() - start) * 1000)
            )

        except CsvPlanningError as exc:
            # Not really a calculation (e.g. "compare the two designs in
            # my report"): answer it from the documents instead.
            planning_message = str(exc)
            route = ROUTE_RAG

        except (CsvAnalysisError, ValueError) as exc:
            response = base_response(
                answer=str(exc),
                llm=None,
                route=ROUTE_CSV,
                latency_ms=round((time.perf_counter() - start) * 1000),
            )

    if response is None and route in {ROUTE_CHAT, ROUTE_HISTORY}:
        response = await answer_chat(question, history, route)

    if response is None:
        try:
            response = await answer_question(
                question=question,
                access_token=token,
                document_id=document_id,
                top_k=top_k,
                include_debug=include_debug,
                history=history or None,
            )

            response["route"] = ROUTE_RAG

        except Exception:
            if planning_message is None:
                raise

            # The spreadsheet plan failed and the document fallback failed
            # too: say what actually went wrong instead of a generic 500.
            logger.exception("Document fallback failed after CSV planning")
            response = base_response(
                answer=planning_message,
                llm=None,
                route=ROUTE_CSV,
                latency_ms=round((time.perf_counter() - start) * 1000),
            )

    response["conversation_id"] = await persist_exchange(
        token, user_id, conversation_id, question, response
    )

    return response
