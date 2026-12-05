import logging

from app.core.config import settings
from app.llm.registry import get_provider
from app.llm.telemetry import tracked_generate


logger = logging.getLogger(__name__)

# Providers that can see images. A text-only fallback cannot answer a
# visual question, so image requests never fall back to a text provider.
VISION_PROVIDERS = ("gemini_vision",)
GEMINI_PROVIDERS = {"gemini", "gemini_vision"}


def _configured_fallbacks() -> list[str]:
    names = [
        name.strip().lower()
        for name in settings.LLM_FALLBACK_PROVIDERS.split(",")
        if name.strip() and name.strip().lower() not in GEMINI_PROVIDERS
    ]

    # Backward compatibility with the previous configuration.
    if not names and settings.LLM_FALLBACK_PROVIDER:
        names = [settings.LLM_FALLBACK_PROVIDER.strip().lower()]

    return names


def build_provider_chain(
    provider_name: str | None = None,
    fallback_providers: list[str] | None = None,
    has_images: bool = False,
) -> list[str]:
    """
    Ordered, de-duplicated list of providers to try.

    Text requests: requested/default provider, then configured text
    fallbacks. Gemini is reserved for explicit image requests.
    Image requests: the vision specialist only.
    """

    if has_images:
        requested = (provider_name or "").strip().lower()

        if requested and requested not in VISION_PROVIDERS:
            raise ValueError(
                f"Provider '{requested}' cannot process images."
            )

        return list(VISION_PROVIDERS)

    primary = (
        provider_name or settings.LLM_DEFAULT_PROVIDER
    ).strip().lower()

    if primary in GEMINI_PROVIDERS:
        raise ValueError(
            "Gemini is reserved for visual requests with image input."
        )

    fallbacks = (
        [
            name.strip().lower()
            for name in fallback_providers
            if name.strip().lower() not in GEMINI_PROVIDERS
        ]
        if fallback_providers is not None
        else _configured_fallbacks()
    )

    return list(dict.fromkeys([primary] + fallbacks))


async def generate_answer(
    prompt: str,
    provider_name: str | None = None,
    system_prompt: str | None = None,
    messages: list[dict] | None = None,
    images: list[dict] | None = None,
    fallback_providers: list[str] | None = None,
    max_tokens: int | None = None,
) -> dict:
    """
    Generate an answer, trying providers in order until one succeeds.

    messages: earlier conversation turns (oldest first) for follow-ups.
    images:   [{"mime_type": ..., "data": bytes}] for visual requests,
              handled only by the Gemini vision specialist.
    fallback_providers: overrides the configured fallback list.
    """

    providers = build_provider_chain(
        provider_name=provider_name,
        fallback_providers=fallback_providers,
        has_images=bool(images),
    )

    primary = providers[0]
    errors = []

    for index, current_provider in enumerate(providers):

        try:
            provider = get_provider(current_provider)

            result = await tracked_generate(
                provider=provider,
                prompt=prompt,
                system_prompt=system_prompt,
                messages=messages,
                images=images,
                max_tokens=max_tokens,
            )

            if not isinstance(result, dict):
                raise RuntimeError(
                    "Provider returned an invalid response."
                )

            if not result.get("answer"):
                raise RuntimeError(
                    "Provider returned an empty answer."
                )

            result["requested_provider"] = primary
            result["fallback_used"] = index > 0
            result["fallback_reason"] = (
                errors[-1] if index > 0 else None
            )

            return result

        except (RuntimeError, ValueError) as exc:

            errors.append(
                f"{current_provider}: {type(exc).__name__}"
            )

            logger.warning(
                "LLM provider failed: %s",
                current_provider,
                exc_info=True,
            )

            if index == len(providers) - 1:
                break

            logger.info(
                "Trying next provider after %s",
                current_provider,
            )

    raise RuntimeError(
        "All configured LLM providers failed. "
        + " | ".join(errors)
    )
