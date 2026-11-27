
import re


STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were",
    "what", "which", "who", "whom", "when", "where",
    "why", "how", "does", "do", "did", "can", "could",
    "would", "should", "will", "about", "from", "into",
    "with", "without", "for", "and", "or", "but",
    "this", "that", "these", "those", "it", "its",
    "in", "on", "at", "to", "of", "by", "as",
    "me", "my", "we", "our", "you", "your",
    "explain", "describe", "tell", "please",
}


def normalize_query(query: str) -> str:
    if not query or not query.strip():
        raise ValueError("Query cannot be empty.")

    query = query.strip().lower()
    query = re.sub(r"\s+", " ", query)

    return query


def extract_query_terms(query: str) -> list[str]:
    words = re.findall(
        r"[a-zA-Z0-9_+-]+",
        normalize_query(query),
    )

    terms = []

    for word in words:
        if word in STOPWORDS:
            continue

        if len(word) <= 1:
            continue

        if word not in terms:
            terms.append(word)

    return terms


def rewrite_query(query: str) -> list[str]:
    """
    Deterministic query rewriting.
    No external LLM request is made.

    Returns the original question and, when useful,
    a keyword-focused alternative.
    """

    original = query.strip()
    normalized = normalize_query(original)

    terms = extract_query_terms(original)

    queries = [original]

    if len(terms) >= 3:
        keyword_query = " ".join(terms)

        if keyword_query.lower() != normalized:
            queries.append(keyword_query)

    # Remove duplicates while preserving order.
    unique_queries = []

    for item in queries:
        if item and item not in unique_queries:
            unique_queries.append(item)

    return unique_queries[:2]
