from groq import AsyncGroq

from app.core.config import settings


class GroqEmbeddingProvider:

    def __init__(self):
        if not settings.GROQ_API_KEY:
            raise ValueError("GROQ_API_KEY is not configured.")

        self.model = settings.GROQ_EMBED_MODEL
        self.dimensions = 768
        self.client = AsyncGroq(
            api_key=settings.GROQ_API_KEY,
            timeout=settings.LLM_REQUEST_TIMEOUT,
            max_retries=0,
        )

    async def embed(
        self,
        texts: list[str],
    ) -> list[list[float]]:
        if not texts:
            return []

        response = await self.client.embeddings.create(
            model=self.model,
            input=texts,
            encoding_format="float",
        )

        embeddings = [
            item.embedding
            for item in sorted(response.data, key=lambda item: item.index)
        ]

        if len(embeddings) != len(texts):
            raise RuntimeError(
                "Embedding count does not match input count."
            )

        for vector in embeddings:
            if len(vector) != self.dimensions:
                raise RuntimeError(
                    "Unexpected embedding dimensions."
                )

        return embeddings

    async def close(self):
        await self.client.close()
