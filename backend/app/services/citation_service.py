
import re
from typing import Any


SOURCE_PATTERN = re.compile(r"\[(S\d+)\]")
SENTENCE_PATTERN = re.compile(r"(?<=[.!?])\s+")


def _get_metadata(chunk: dict[str, Any]) -> dict[str, Any]:
    metadata = chunk.get("metadata")
    return metadata if isinstance(metadata, dict) else {}


def _get_source_label(chunk: dict[str, Any]) -> str | None:
    label = chunk.get("source_label")

    if label:
        return str(label)

    label = _get_metadata(chunk).get("source_label")
    return str(label) if label else None


def _get_page_number(chunk: dict[str, Any]) -> int | None:
    metadata = _get_metadata(chunk)
    page = metadata.get("page_number", chunk.get("page_number"))

    try:
        return int(page) if page is not None else None
    except (TypeError, ValueError):
        return None


def _get_document_title(chunk: dict[str, Any]) -> str | None:
    metadata = _get_metadata(chunk)

    return (
        chunk.get("document_title")
        or metadata.get("document_title")
        or chunk.get("title")
    )


def _get_filename(chunk: dict[str, Any]) -> str | None:
    metadata = _get_metadata(chunk)

    return (
        chunk.get("original_filename")
        or metadata.get("original_filename")
        or chunk.get("filename")
    )


def extract_source_labels(text: str) -> list[str]:
    if not text:
        return []

    return list(dict.fromkeys(SOURCE_PATTERN.findall(text)))


def validate_citations(
    answer: str,
    chunks: list[dict[str, Any]],
) -> dict[str, Any]:

    source_map: dict[str, dict[str, Any]] = {}

    for chunk in chunks:
        label = _get_source_label(chunk)

        if not label:
            continue

        source_map[label] = {
            "source_label": label,
            "chunk_id": chunk.get("chunk_id") or chunk.get("id"),
            "document_id": chunk.get("document_id"),
            "document_title": _get_document_title(chunk),
            "filename": _get_filename(chunk),
            "page_number": _get_page_number(chunk),
            "similarity": chunk.get("similarity"),
            "retrieval_score": (
                chunk.get("final_rank_score")
                or chunk.get("rerank_score")
                or chunk.get("hybrid_score")
            ),
        }

    used_labels = extract_source_labels(answer or "")

    valid_labels = [
        label for label in used_labels
        if label in source_map
    ]

    invalid_labels = [
        label for label in used_labels
        if label not in source_map
    ]

    citations = [
        source_map[label]
        for label in valid_labels
    ]

    sentences = [
        sentence.strip()
        for sentence in SENTENCE_PATTERN.split(answer or "")
        if sentence.strip()
    ]

    substantive_sentences = [
        sentence
        for sentence in sentences
        if len(sentence.split()) >= 5
    ]

    cited_sentences = [
        sentence
        for sentence in substantive_sentences
        if SOURCE_PATTERN.search(sentence)
    ]

    total_sentences = len(substantive_sentences)
    cited_count = len(cited_sentences)

    coverage = (
        round(cited_count / total_sentences, 4)
        if total_sentences
        else 0.0
    )

    return {
        "citations": citations,
        "used_source_labels": used_labels,
        "valid_source_labels": valid_labels,
        "invalid_source_labels": invalid_labels,
        "citation_coverage": coverage,
        "cited_sentence_count": cited_count,
        "substantive_sentence_count": total_sentences,
        "uncited_sentence_count": total_sentences - cited_count,
        "all_citations_valid": (
            bool(used_labels) and not invalid_labels
        ),
    }
