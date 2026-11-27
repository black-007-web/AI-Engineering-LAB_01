
from typing import Any


def estimate_tokens(text: str) -> int:
    """
    Lightweight token approximation.
    This is not a provider's exact tokenizer.
    """
    return max(1, len(text) // 4)


def build_context(
    chunks: list[dict[str, Any]],
    max_context_tokens: int = 1800,
) -> tuple[str, list[dict[str, Any]]]:

    selected: list[dict[str, Any]] = []
    context_parts: list[str] = []
    used_tokens = 0

    for chunk in chunks:
        content = str(chunk.get("content") or "").strip()

        if not content:
            continue

        metadata = chunk.get("metadata")
        metadata = dict(metadata) if isinstance(metadata, dict) else {}

        # Label based on selected position, not retrieved position.
        next_label = f"S{len(selected) + 1}"

        page = metadata.get("page_number")

        source_description = (
            f"[{next_label}] [Page {page}]"
            if page is not None
            else f"[{next_label}]"
        )

        formatted = f"{source_description}\n{content}"
        tokens = estimate_tokens(formatted)

        if used_tokens + tokens > max_context_tokens:
            continue

        item = dict(chunk)
        item["source_label"] = next_label

        metadata["source_label"] = next_label
        item["metadata"] = metadata

        selected.append(item)
        context_parts.append(formatted)
        used_tokens += tokens

    context = "\n\n---\n\n".join(context_parts)

    return context, selected
