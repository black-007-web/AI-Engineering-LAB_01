
from app.llm.ollama_embeddings import (
    OllamaEmbeddingProvider,
)
from app.llm.groq_embeddings import GroqEmbeddingProvider


def get_embedding_provider(
    provider_name: str = "groq",
):

    if provider_name == "ollama":
        return OllamaEmbeddingProvider()
    if provider_name == "groq":
        return GroqEmbeddingProvider()

    raise ValueError(
        f"Unsupported embedding provider: {provider_name}"
    )
