
import re
from typing import Any


STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were",
    "what", "which", "who", "when", "where", "why",
    "how", "does", "do", "did", "can", "could",
    "would", "should", "will", "about", "from",
    "with", "for", "and", "or", "this", "that",
    "these", "those", "it", "in", "on", "at",
    "to", "of", "by", "as", "explain", "describe",
}


def tokenize(text: str) -> set[str]:
    words = re.findall(
        r"[a-zA-Z0-9_+-]+",
        (text or "").lower(),
    )

    return {
        word
        for word in words
        if len(word) > 1 and word not in STOPWORDS
    }


def keyword_coverage(
    query_terms: set[str],
    content: str,
) -> float:

    if not query_terms:
        return 0.0

    content_terms = tokenize(content)

    matches = query_terms.intersection(content_terms)

    return len(matches) / len(query_terms)


def phrase_match(query: str, content: str) -> float:
    normalized_query = " ".join(query.lower().split())
    normalized_content = " ".join(content.lower().split())

    if len(normalized_query) < 5:
        return 0.0

    return (
        1.0
        if normalized_query in normalized_content
        else 0.0
    )


def jaccard_similarity(
    first: str,
    second: str,
) -> float:

    first_terms = tokenize(first)
    second_terms = tokenize(second)

    if not first_terms or not second_terms:
        return 0.0

    intersection = len(first_terms.intersection(second_terms))
    union = len(first_terms.union(second_terms))

    return intersection / union if union else 0.0


def _relevance_score(
    query: str,
    chunk: dict[str, Any],
    max_hybrid_score: float,
) -> float:

    content = chunk.get("content", "")

    hybrid_score = float(
        chunk.get("hybrid_score") or 0.0
    )

    normalized_hybrid = (
        hybrid_score / max_hybrid_score
        if max_hybrid_score > 0
        else 0.0
    )

    query_terms = tokenize(query)

    coverage = keyword_coverage(
        query_terms,
        content,
    )

    exact_phrase = phrase_match(
        query,
        content,
    )

    return (
        0.60 * normalized_hybrid
        + 0.30 * coverage
        + 0.10 * exact_phrase
    )


def rerank_chunks(
    query: str,
    chunks: list[dict[str, Any]],
    top_k: int = 5,
    diversity_lambda: float = 0.80,
) -> list[dict[str, Any]]:

    if not chunks:
        return []

    top_k = max(1, min(top_k, len(chunks)))

    diversity_lambda = max(
        0.0,
        min(diversity_lambda, 1.0),
    )

    max_hybrid_score = max(
        (
            float(chunk.get("hybrid_score") or 0.0)
            for chunk in chunks
        ),
        default=0.0,
    )

    candidates = []

    seen_ids = set()
    seen_content = set()

    for chunk in chunks:
        chunk_id = chunk.get("chunk_id") or chunk.get("id")
        content = chunk.get("content", "")

        normalized_content = " ".join(
            content.lower().split()
        )

        if chunk_id and chunk_id in seen_ids:
            continue

        if normalized_content in seen_content:
            continue

        if chunk_id:
            seen_ids.add(chunk_id)

        seen_content.add(normalized_content)

        item = dict(chunk)

        item["rerank_score"] = _relevance_score(
            query,
            item,
            max_hybrid_score,
        )

        candidates.append(item)

    selected = []

    while candidates and len(selected) < top_k:

        best_candidate = None
        best_score = float("-inf")

        for candidate in candidates:
            relevance = candidate["rerank_score"]

            redundancy = 0.0

            if selected:
                redundancy = max(
                    jaccard_similarity(
                        candidate.get("content", ""),
                        previous.get("content", ""),
                    )
                    for previous in selected
                )

            final_score = (
                diversity_lambda * relevance
                - (1.0 - diversity_lambda) * redundancy
            )

            if final_score > best_score:
                best_score = final_score
                best_candidate = candidate

        if best_candidate is None:
            break

        best_candidate["final_rank_score"] = best_score

        selected.append(best_candidate)
        candidates.remove(best_candidate)

    return selected
