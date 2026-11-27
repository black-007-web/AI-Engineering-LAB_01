
from app.llm.groq_provider import GroqProvider
from app.llm.ollama_provider import OllamaProvider
from app.llm.gemini_provider import GeminiProvider


def get_provider(provider_name: str):

    provider_name = provider_name.strip().lower()

    if provider_name == "groq":
        return GroqProvider()

    if provider_name == "gemini":
        return GeminiProvider()

    if provider_name == "ollama":
        return OllamaProvider()

    raise ValueError(
        f"Unsupported LLM provider: {provider_name}"
    )
