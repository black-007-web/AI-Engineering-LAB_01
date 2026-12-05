import logging

from groq import AsyncGroq

from app.core.config import settings
from app.llm.base import build_chat_messages


logger = logging.getLogger(__name__)


def _supports_reasoning_effort(model: str) -> bool:
    # reasoning_effort is accepted by the gpt-oss reasoning models only.
    return "gpt-oss" in model.lower()


class GroqProvider:

    def __init__(
        self,
        model: str | None = None,
        label: str = "groq",
    ):
        if not settings.GROQ_API_KEY:
            raise ValueError("GROQ_API_KEY is not configured.")

        self.model = model or settings.GROQ_MODEL
        self.label = label

        self.client = AsyncGroq(
            api_key=settings.GROQ_API_KEY,
            timeout=settings.LLM_REQUEST_TIMEOUT,
            max_retries=0,
        )

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        messages: list[dict] | None = None,
        images: list[dict] | None = None,
        max_tokens: int | None = None,
    ) -> dict:

        if images:
            # Groq is the text provider; visual work goes to Gemini.
            raise RuntimeError(
                "Groq text provider does not accept image input."
            )

        chat_messages = build_chat_messages(
            prompt=prompt,
            system_prompt=system_prompt,
            messages=messages,
        )

        request = {
            "model": self.model,
            "messages": chat_messages,
            "max_completion_tokens": max_tokens or settings.LLM_MAX_COMPLETION_TOKENS,
            "stream": False,
        }

        if _supports_reasoning_effort(self.model):
            request["reasoning_effort"] = "medium"

        try:
            completion = await self.client.chat.completions.create(
                **request
            )

            choice = completion.choices[0]
            usage = completion.usage

            return {
                "answer": choice.message.content or "",
                "provider": self.label,
                "model": self.model,
                "input_tokens": (
                    usage.prompt_tokens if usage else None
                ),
                "output_tokens": (
                    usage.completion_tokens if usage else None
                ),
                "finish_reason": choice.finish_reason,
            }

        except Exception as exc:
            logger.exception("Groq generation failed")

            raise RuntimeError(
                f"Groq request failed: {type(exc).__name__}"
            ) from exc

    async def close(self):
        await self.client.close()
