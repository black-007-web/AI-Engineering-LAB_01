from app.core.config import settings
from app.llm.groq_provider import GroqProvider
from app.llm.ollama_provider import OllamaProvider
from app.llm.gemini_provider import GeminiProvider


# Provider names accepted by get_provider(). The "groq_light" and
# "gemini_vision" names are role-specific variants of the base providers.
PROVIDER_NAMES = (
    "groq",
    "groq_light",
    "gemini",
    "gemini_vision",
    "ollama",
)


def get_provider(provider_name: str):

    provider_name = provider_name.strip().lower()

    if provider_name == "groq":
        return GroqProvider()

    if provider_name == "groq_light":
        return GroqProvider(
            model=settings.GROQ_LIGHT_MODEL,
            label="groq_light",
        )

    if provider_name == "gemini":
        return GeminiProvider()

    if provider_name == "gemini_vision":
        return GeminiProvider(
            model=settings.GEMINI_VISION_MODEL,
            label="gemini_vision",
            timeout=settings.GEMINI_VISION_TIMEOUT,
        )

    if provider_name == "ollama":
        return OllamaProvider()

    raise ValueError(
        f"Unsupported LLM provider: {provider_name}"
    )
