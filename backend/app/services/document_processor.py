
from typing import Any

import httpx

from app.core.config import settings
from app.llm.embedding_registry import get_embedding_provider
from app.services.document_extraction import extract_document
from app.services.chunking import chunk_document


BUCKET = "knowledge-documents"

EMBEDDING_DIMENSIONS = 768
EMBEDDING_BATCH_SIZE = 16


def get_headers(access_token: str) -> dict[str, str]:
    return {
        "apikey": settings.SUPABASE_PUBLISHABLE_KEY,
        "Authorization": f"Bearer {access_token}",
    }


async def generate_embeddings(
    texts: list[str],
) -> list[list[float]]:

    provider = get_embedding_provider("nomic")
    all_embeddings = []

    for start in range(0, len(texts), EMBEDDING_BATCH_SIZE):
        batch = texts[
            start:start + EMBEDDING_BATCH_SIZE
        ]

        embeddings = await provider.embed(
            batch,
            task_type="search_document",
        )

        if len(embeddings) != len(batch):
            raise RuntimeError(
                "Embedding count does not match batch size."
            )

        for embedding in embeddings:
            if len(embedding) != EMBEDDING_DIMENSIONS:
                raise RuntimeError(
                    "Unexpected embedding dimensions. "
                    f"Expected {EMBEDDING_DIMENSIONS}, "
                    f"received {len(embedding)}."
                )

        all_embeddings.extend(embeddings)

    return all_embeddings


async def process_document(
    access_token: str,
    document_id: str,
    owner_id: str,
    storage_path: str,
    filename: str,
) -> int:

    headers = get_headers(access_token)

    async with httpx.AsyncClient(timeout=120.0) as client:

        storage_url = (
            f"{settings.SUPABASE_URL}/storage/v1/object/"
            f"{BUCKET}/{storage_path}"
        )

        response = await client.get(
            storage_url,
            headers=headers,
        )
        response.raise_for_status()

        file_content = response.content

        pages = extract_document(
            filename,
            file_content,
        )

        if not pages:
            raise ValueError(
                "No extractable content found in this document."
            )

        chunks = chunk_document(pages)

        if not chunks:
            raise ValueError(
                "Document did not produce any text chunks."
            )

        for chunk in chunks:
            metadata: dict[str, Any] = chunk["metadata"]

            metadata["source_filename"] = filename
            metadata["document_id"] = document_id

        texts = [
            chunk["content"]
            for chunk in chunks
        ]

        embeddings = await generate_embeddings(texts)

        if len(embeddings) != len(chunks):
            raise RuntimeError(
                "Final embedding count does not match chunk count."
            )

        records = []

        for chunk, embedding in zip(chunks, embeddings):
            records.append({
                "chunk_index": chunk["chunk_index"],
                "content": chunk["content"],
                "embedding": embedding,
                "metadata": chunk["metadata"],
            })

        rpc_url = (
            f"{settings.SUPABASE_URL}/rest/v1/rpc/"
            "replace_document_chunks"
        )

        rpc_response = await client.post(
            rpc_url,
            headers={
                **headers,
                "Content-Type": "application/json",
            },
            json={
                "p_document_id": document_id,
                "p_chunks": records,
            },
        )

        rpc_response.raise_for_status()

    return len(chunks)
