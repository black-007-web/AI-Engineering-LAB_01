
import logging

from groq import AsyncGroq

from app.core.config import settings


logger = logging.getLogger(__name__)


class GroqProvider:

    def __init__(self):
        if not settings.GROQ_API_KEY:
            raise ValueError("GROQ_API_KEY is not configured.")

        self.model = settings.GROQ_MODEL

        self.client = AsyncGroq(
            api_key=settings.GROQ_API_KEY,
            timeout=settings.LLM_REQUEST_TIMEOUT,
            max_retries=0,
        )

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
    ) -> dict:

        messages = []

        if system_prompt:
            messages.append({
                "role": "system",
                "content": system_prompt,
            })

        messages.append({
            "role": "user",
            "content": prompt,
        })

        try:
            completion = await self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                max_completion_tokens=settings.LLM_MAX_COMPLETION_TOKENS,
                reasoning_effort="medium",
                stream=False,
            )

            choice = completion.choices[0]
            usage = completion.usage

            return {
                "answer": choice.message.content or "",
                "provider": "groq",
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
