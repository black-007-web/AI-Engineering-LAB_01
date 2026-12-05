"""
Deterministic request classification for K7X.

Decides which service should handle a message. It never calls an LLM, so
routing adds no latency or cost and is fully testable.

Routes
    chat     Groq, no document evidence (greetings, general questions)
    rag      Nomic retrieval + Groq (questions about uploaded documents)
    history  Supabase conversation history + Groq
    csv      Pandas calculation + Groq explanation
    ocr      Tesseract text extraction only (no LLM)
    vision   Gemini visual specialist (diagrams, charts, scans, visual Q&A)
"""

import re
from dataclasses import dataclass


ROUTE_CHAT = "chat"
ROUTE_RAG = "rag"
ROUTE_HISTORY = "history"
ROUTE_CSV = "csv"
ROUTE_OCR = "ocr"
ROUTE_VISION = "vision"

ALL_ROUTES = (
    ROUTE_CHAT,
    ROUTE_RAG,
    ROUTE_HISTORY,
    ROUTE_CSV,
    ROUTE_OCR,
    ROUTE_VISION,
)


@dataclass(frozen=True)
class RouteDecision:
    route: str
    reason: str


_GREETING = re.compile(
    r"^\s*(hi|hello|hey|hii+|good\s+(morning|afternoon|evening)|"
    r"thanks|thank\s+you|thx|ok(ay)?|bye|goodbye|"
    r"how\s+are\s+you|who\s+are\s+you|what\s+can\s+you\s+do|"
    r"what\s+is\s+your\s+name)\b[\s\S]{0,40}$",
    re.IGNORECASE,
)

_HISTORY = re.compile(
    r"\b(what\s+did\s+i\s+(ask|say|tell)|"
    r"(my|the)\s+(previous|last|earlier)\s+(question|message)|"
    r"earlier\s+(question|message|conversation)|"
    r"(we|i)\s+(discussed|talked\s+about|asked)\s+(earlier|before)|"
    r"you\s+(said|told\s+me|mentioned)\s+(earlier|before)|"
    r"as\s+i\s+(said|asked)\s+(earlier|before)|"
    r"remind\s+me\s+what)\b",
    re.IGNORECASE,
)

_DOCUMENT_QUERY = re.compile(
    r"\b(document|documents|file|files|pdf|report|reports|"
    r"knowledge\s+base|uploaded|upload|dataset|datasets|"
    r"spreadsheet|according\s+to|in\s+the\s+(?:document|file|report))\b",
    re.IGNORECASE,
)

_CSV_CONTEXT = re.compile(
    r"\b(csv|spreadsheets?|datasets?|data\s+sets?|columns?|rows?)\b",
    re.IGNORECASE,
)

_CALCULATION = re.compile(
    r"\b(total|sum|average|avg|mean|median|mode|count|how\s+many|"
    r"maximum|minimum|max|min|highest|lowest|top\s+\d+|"
    r"group(ed)?\s+by|per\s+\w+|filter|sort(ed)?|order(ed)?\s+by|"
    r"percent(age)?|ratio|growth|trend|correlat\w*|"
    r"std|standard\s+deviation|variance|distribution|"
    r"compare|difference\s+between|calculate|compute|statistics?)\b",
    re.IGNORECASE,
)

# "Performance" questions over people, regions or products ("3 poorest
# salespeople", "which region manager should I fire"). They have no
# calculation keyword but are answered by ranking the spreadsheet.
_PERFORMANCE_WORD = re.compile(
    r"\b(perform\w*|poor(?:est|ly)?|worst|best|bottom|weak(?:est)?|strong(?:est)?|"
    r"rank\w*|under-?perform\w*|lagging|leading|struggling|fire|firing|"
    r"terminate|lay\s*off|promote|promotion|bonus|concern|reward)\b",
    re.IGNORECASE,
)
_BUSINESS_ENTITY = re.compile(
    r"\b(sales\s*(?:person|people|rep\w*|man|men)|salesperson|salespeople|"
    r"regions?|managers?|products?|customers?|branch(?:es)?|stores?|"
    r"employees?|teams?|agents?|sellers?|categor(?:y|ies)|items?|countr(?:y|ies)|"
    r"cit(?:y|ies)|suppliers?|vendors?|reps?)\b",
    re.IGNORECASE,
)


def is_performance_question(question: str | None) -> bool:
    text = question or ""
    return bool(
        _PERFORMANCE_WORD.search(text) and _BUSINESS_ENTITY.search(text)
    )


_TEXT_EXTRACTION = re.compile(
    r"\b(extract|transcribe|ocr|copy)\b.{0,30}\b(text|words|writing)\b|"
    r"\bread\s+(the\s+)?text\b|\bwhat\s+does\s+(it|this|the\s+\w+)\s+say\b|"
    r"\bget\s+the\s+text\b|\bocr\b",
    re.IGNORECASE,
)

# Signals that the user wants the picture *understood*, not just read.
# Object nouns such as "image", "photo" or "screenshot" are deliberately
# excluded: "extract text from this image" must still be plain OCR.
_VISUAL_UNDERSTANDING = re.compile(
    r"\b(diagram|chart|graph|plot|figure|flow\s*chart|architecture|"
    r"table|layout|describe|explain|interpret|analy[sz]e|"
    r"summari[sz]e|what\s+(is|are)\s+(in|shown|happening)|trend|"
    r"handwrit\w*|compare)\b",
    re.IGNORECASE,
)


def looks_like_calculation(question: str | None) -> bool:
    """Cheap check used to decide whether a CSV lookup is worth making."""

    return bool(
        _CALCULATION.search(question or "")
        or is_performance_question(question)
    )


def classify_request(
    question: str | None,
    *,
    has_image: bool = False,
    has_csv: bool = False,
    has_documents: bool = False,
) -> RouteDecision:
    """
    Pick a route for one message.

    has_image      an image or scanned page was attached to this message
    has_csv        the target document is a CSV dataset
    has_documents  an explicit document selection or document-backed
                   conversation is active. General questions default to chat.

    Priority: image > csv > history > greeting > rag/chat.
    """

    text = (question or "").strip()

    if has_image:
        if not text:
            return RouteDecision(
                ROUTE_OCR, "image without a question: extract its text"
            )

        if _TEXT_EXTRACTION.search(text) and not _VISUAL_UNDERSTANDING.search(
            _TEXT_EXTRACTION.sub("", text)
        ):
            return RouteDecision(
                ROUTE_OCR, "image text extraction requested"
            )

        return RouteDecision(
            ROUTE_VISION, "question about an attached image"
        )

    if (
        has_csv
        and (_CALCULATION.search(text) or is_performance_question(text))
        and (
            not _DOCUMENT_QUERY.search(text)
            or _CSV_CONTEXT.search(text)
        )
    ):
        return RouteDecision(
            ROUTE_CSV, "calculation over a CSV dataset"
        )

    if _HISTORY.search(text):
        return RouteDecision(
            ROUTE_HISTORY, "refers to earlier conversation"
        )

    if _GREETING.match(text):
        return RouteDecision(ROUTE_CHAT, "greeting or small talk")

    if has_documents or _DOCUMENT_QUERY.search(text):
        return RouteDecision(ROUTE_RAG, "question about the user's documents")

    if not has_csv:
        return RouteDecision(
            ROUTE_CHAT, "general conversation without document context"
        )

    return RouteDecision(ROUTE_CHAT, "general question; no CSV calculation requested")
