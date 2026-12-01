import httpx

from app.core.config import settings


NOMIC_EMBEDDING_URL = (
    "https://api-atlas.nomic.ai/v1/embedding/text"
)

MAX_BATCH_SIZE = 10


class NomicEmbeddingProvider:

    def __init__(self):
        if not settings.NOMIC_API_KEY:
            raise ValueError(
                "NOMIC_API_KEY is not configured."
            )

        self.model = settings.NOMIC_EMBED_MODEL
        self.dimensions = 768
        self.timeout = max(
            60.0,
            settings.LLM_REQUEST_TIMEOUT,
        )

    async def embed(
        self,
        texts: list[str],
        task_type: str = "search_query",
    ) -> list[list[float]]:

        if not texts:
            return []

        if task_type not in {
            "search_query",
            "search_document",
        }:
            raise ValueError(
                f"Unsupported Nomic task type: {task_type}"
            )

        all_embeddings = []

        async with httpx.AsyncClient(
            timeout=self.timeout
        ) as client:

            for start in range(
                0,
                len(texts),
                MAX_BATCH_SIZE,
            ):

                batch = texts[
                    start:start + MAX_BATCH_SIZE
                ]

                response = await client.post(
                    NOMIC_EMBEDDING_URL,
                    headers={
                        "Authorization": (
                            f"Bearer {settings.NOMIC_API_KEY}"
                        ),
                        "Content-Type": "application/json",
                    },
                    json={
                        "model": self.model,
                        "texts": batch,
                        "task_type": task_type,
                        "dimensionality": self.dimensions,
                    },
                )

                response.raise_for_status()

                result = response.json()
                embeddings = result.get("embeddings")

                if not isinstance(embeddings, list):
                    raise RuntimeError(
                        "Nomic API response did not contain "
                        "an embeddings list."
                    )

                if len(embeddings) != len(batch):
                    raise RuntimeError(
                        "Nomic embedding count does not "
                        "match input batch size."
                    )

                for vector in embeddings:

                    if len(vector) != self.dimensions:
                        raise RuntimeError(
                            "Unexpected embedding dimensions. "
                            f"Expected {self.dimensions}, "
                            f"received {len(vector)}."
                        )

                    all_embeddings.append(vector)

        if len(all_embeddings) != len(texts):
            raise RuntimeError(
                "Final embedding count does not match input count."
            )

        return all_embeddings