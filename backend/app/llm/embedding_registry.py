from app.llm.ollama_embeddings import (
    OllamaEmbeddingProvider,
)
from app.llm.groq_embeddings import (
    GroqEmbeddingProvider,
)
from app.llm.nomic_embeddings import (
    NomicEmbeddingProvider,
)


def get_embedding_provider(
    provider_name: str = "nomic",
):

    if provider_name == "nomic":
        return NomicEmbeddingProvider()

    if provider_name == "groq":
        return GroqEmbeddingProvider()

    if provider_name == "ollama":
        return OllamaEmbeddingProvider()

    raise ValueError(
        f"Unsupported embedding provider: {provider_name}"
    )
