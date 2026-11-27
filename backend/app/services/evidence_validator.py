
import re
from typing import Any


SOURCE_PATTERN = re.compile(r"\[(S\d+)\]")

ABSTENTION_PATTERNS = (
    "the provided evidence does not",
    "the available evidence does not",
    "the document does not specify",
    "the document does not state",
    "the evidence does not contain",
    "cannot be determined from the provided",
    "not available in the provided",
    "not stated in the document",
    "no information is provided",
    "couldn't find sufficient information",
    "could not find sufficient information",
)

STOPWORDS = {
    "a", "an", "the", "and", "or", "but", "if", "then", "than",
    "is", "am", "are", "was", "were", "be", "been", "being",
    "to", "of", "in", "on", "at", "by", "for", "from", "with",
    "as", "it", "its", "this", "that", "these", "those",
    "what", "which", "who", "when", "where", "why", "how",
    "do", "does", "did", "can", "could", "would", "should",
    "will", "may", "might", "has", "have", "had",
    "their", "they", "them", "we", "our", "you", "your",
    "into", "through", "using", "used", "also", "such",
    "project", "proposed", "following",
}


def _tokens(text: str) -> set[str]:
    words = re.findall(r"[a-zA-Z0-9]+", text.lower())

    return {
        word
        for word in words
        if len(word) > 2 and word not in STOPWORDS
    }


def _split_sentences(text: str) -> list[str]:
    lines = text.replace("\r\n", "\n").split("\n")
    sentences: list[str] = []

    for line in lines:
        line = line.strip()

        if not line:
            continue

        parts = re.split(
            r"(?<=[.!?])\s+(?=[A-Z0-9*#-])",
            line,
        )

        sentences.extend(
            part.strip()
            for part in parts
            if part.strip()
        )

    return sentences


def _is_abstention(sentence: str) -> bool:
    normalized = sentence.lower()

    return any(
        phrase in normalized
        for phrase in ABSTENTION_PATTERNS
    )


def _chunk_label(chunk: dict[str, Any]) -> str | None:
    metadata = chunk.get("metadata")

    if isinstance(metadata, dict):
        label = metadata.get("source_label")
        if label:
            return str(label)

    label = chunk.get("source_label")
    return str(label) if label else None


def _get_candidate_chunks(
    sentence: str,
    chunks: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    labels = set(SOURCE_PATTERN.findall(sentence))

    if not labels:
        return chunks

    return [
        chunk
        for chunk in chunks
        if _chunk_label(chunk) in labels
    ]


def _sentence_evidence_score(
    sentence: str,
    chunks: list[dict[str, Any]],
) -> float:
    sentence_tokens = _tokens(
        SOURCE_PATTERN.sub("", sentence)
    )

    if len(sentence_tokens) < 2 or not chunks:
        return 0.0

    best_score = 0.0

    for chunk in chunks:
        content = str(chunk.get("content") or "")
        chunk_tokens = _tokens(content)

        if not chunk_tokens:
            continue

        overlap = sentence_tokens.intersection(chunk_tokens)

        if len(overlap) < 2:
            continue

        coverage = len(overlap) / min(
            len(sentence_tokens),
            8,
        )

        best_score = max(best_score, coverage)

    return min(best_score, 1.0)


def validate_answer_evidence(
    answer: str,
    chunks: list[dict[str, Any]],
    min_sentence_score: float = 0.22,
) -> dict[str, Any]:

    if not answer or not answer.strip():
        return {
            "answer": "",
            "supported": False,
            "evidence_score": 0.0,
            "supported_sentences": 0,
            "unsupported_sentences": 0,
            "filtered_sentences": [],
        }

    sentences = _split_sentences(answer)

    kept_sentences: list[str] = []
    filtered_sentences: list[str] = []
    sentence_scores: list[float] = []

    for sentence in sentences:

        # Preserve abstention statements without irrelevant citations.
        if _is_abstention(sentence):
            cleaned_sentence = SOURCE_PATTERN.sub(
                "", sentence
            ).strip()

            kept_sentences.append(cleaned_sentence)
            continue

        candidates = _get_candidate_chunks(
            sentence,
            chunks,
        )

        score = _sentence_evidence_score(
            sentence,
            candidates,
        )

        sentence_scores.append(score)

        if score >= min_sentence_score:
            kept_sentences.append(sentence)
        else:
            filtered_sentences.append(sentence)

    supported_count = sum(
        1
        for score in sentence_scores
        if score >= min_sentence_score
    )

    evidence_score = (
        sum(sentence_scores) / len(sentence_scores)
        if sentence_scores
        else 0.0
    )

    return {
        "answer": "\n".join(kept_sentences).strip(),
        "supported": supported_count > 0,
        "evidence_score": round(evidence_score, 4),
        "supported_sentences": supported_count,
        "unsupported_sentences": len(filtered_sentences),
        "filtered_sentences": filtered_sentences,
    }
