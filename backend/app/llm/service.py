
import logging

from app.core.config import settings
from app.llm.registry import get_provider
from app.llm.telemetry import tracked_generate


logger = logging.getLogger(__name__)


async def generate_answer(
    prompt: str,
    provider_name: str | None = None,
    system_prompt: str | None = None,
) -> dict:

    primary = (
        provider_name or settings.LLM_DEFAULT_PROVIDER
    ).strip().lower()

    fallback_names = [
        name.strip().lower()
        for name in settings.LLM_FALLBACK_PROVIDERS.split(",")
        if name.strip()
    ]

    # Backward compatibility with the previous configuration.
    if not fallback_names and settings.LLM_FALLBACK_PROVIDER:
        fallback_names = [
            settings.LLM_FALLBACK_PROVIDER.strip().lower()
        ]

    providers = list(dict.fromkeys(
        [primary] + fallback_names
    ))

    errors = []

    for index, current_provider in enumerate(providers):

        try:
            provider = get_provider(current_provider)

            result = await tracked_generate(
                provider=provider,
                prompt=prompt,
                system_prompt=system_prompt,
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
