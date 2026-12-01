
import httpx

from app.core.config import settings
from app.llm.embedding_registry import get_embedding_provider

from app.services.query_intelligence import rewrite_query
from app.services.reranking import rerank_chunks


DEFAULT_TOP_K = 5
MAX_TOP_K = 20

CANDIDATE_COUNT = 30
MAX_CANDIDATE_COUNT = 100

RRF_K = 60


def get_headers(access_token: str) -> dict[str, str]:
    return {
        "apikey": settings.SUPABASE_PUBLISHABLE_KEY,
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }

def _fuse_results(
    result_sets: list[list[dict]],
) -> list[dict]:

    fused = {}

    for results in result_sets:
        for rank, result in enumerate(results, start=1):

            chunk_id = (
                result.get("chunk_id")
                or result.get("id")
            )

            if not chunk_id:
                continue

            if chunk_id not in fused:
                fused[chunk_id] = {
                    **result,
                    "query_fusion_score": 0.0,
                    "query_variant_count": 0,
                }

            fused[chunk_id]["query_fusion_score"] += (
                1.0 / (RRF_K + rank)
            )

            fused[chunk_id]["query_variant_count"] += 1

            existing_similarity = (
                fused[chunk_id].get("similarity")
            )

            new_similarity = result.get("similarity")

            if (
                new_similarity is not None
                and (
                    existing_similarity is None
                    or new_similarity > existing_similarity
                )
            ):
                fused[chunk_id]["similarity"] = new_similarity

    # Assign hybrid_score after all variants have been fused
    for item in fused.values():
        item["hybrid_score"] = item["query_fusion_score"]

    return sorted(
        fused.values(),
        key=lambda item: item["query_fusion_score"],
        reverse=True,
    )


async def retrieve_chunks(
    question: str,
    access_token: str,
    document_id: str | None = None,
    top_k: int = DEFAULT_TOP_K,
) -> list[dict]:

    if not question or not question.strip():
        raise ValueError("Question cannot be empty.")

    if not access_token:
        raise ValueError("Authentication token is required.")

    top_k = max(1, min(top_k, MAX_TOP_K))

    candidate_count = min(
        max(CANDIDATE_COUNT, top_k * 5),
        MAX_CANDIDATE_COUNT,
    )

    # =====================================
    # 1. GENERATE QUERY VARIANTS
    # =====================================

    query_variants = rewrite_query(question)

    # =====================================
    # 2. GENERATE EMBEDDINGS IN ONE BATCH
    # =====================================

    embedding_provider = get_embedding_provider("nomic")

    query_embeddings = await embedding_provider.embed(
        query_variants,
        task_type="search_query",
    )

    if len(query_embeddings) != len(query_variants):
        raise RuntimeError(
            "Query embedding count does not match query count."
        )

    for embedding in query_embeddings:
        if len(embedding) != 768:
            raise RuntimeError(
                "Query embedding dimension mismatch. "
                "Expected 768 dimensions."
            )

    # =====================================
    # 3. EXECUTE HYBRID SEARCH
    # =====================================

    rpc_url = (
        f"{settings.SUPABASE_URL}/rest/v1/rpc/"
        "hybrid_search_document_chunks"
    )

    result_sets = []

    async with httpx.AsyncClient(timeout=60.0) as client:

        for query, embedding in zip(
            query_variants,
            query_embeddings,
        ):

            payload = {
                "p_query_embedding": embedding,
                "p_query_text": query,
                "p_match_count": candidate_count,
                "p_filter_document_id": document_id,
                "p_candidate_count": candidate_count,
            }

            response = await client.post(
                rpc_url,
                headers=get_headers(access_token),
                json=payload,
            )

            response.raise_for_status()

            results = response.json()

            result_sets.append(results)

    # =====================================
    # 4. FUSE QUERY RESULTS
    # =====================================

    fused_results = _fuse_results(result_sets)

    if not fused_results:
        return []

    # =====================================
    # 5. PREPARE DOCUMENT METADATA
    # =====================================

    for result in fused_results:
        metadata = result.get("metadata") or {}

        metadata.setdefault(
            "document_title",
            result.get("document_title"),
        )

        result["metadata"] = metadata
        result["retrieval_method"] = "hybrid_multi_query"

    # =====================================
    # 6. LOCAL RERANKING
    # =====================================

    reranked_results = rerank_chunks(
        query=question,
        chunks=fused_results,
        top_k=top_k,
        diversity_lambda=0.80,
    )

    return reranked_results
