import time

from google import genai
from google.genai import types

from app.core.config import settings


def _build_contents(
    prompt: str,
    messages: list[dict] | None,
    images: list[dict] | None,
):
    """
    Plain text stays a plain string (unchanged behaviour). Conversation
    history and/or images switch to structured contents.
    """

    if not messages and not images:
        return prompt

    contents = []

    for turn in messages or []:
        role = str(turn.get("role") or "").strip().lower()
        text = str(turn.get("content") or "").strip()

        if role not in {"user", "assistant"} or not text:
            continue

        contents.append(
            types.Content(
                role="model" if role == "assistant" else "user",
                parts=[types.Part.from_text(text=text)],
            )
        )

    parts = []

    for image in images or []:
        parts.append(
            types.Part.from_bytes(
                data=image["data"],
                mime_type=image["mime_type"],
            )
        )

    parts.append(types.Part.from_text(text=prompt))

    contents.append(types.Content(role="user", parts=parts))

    return contents


class GeminiProvider:

    def __init__(
        self,
        model: str | None = None,
        label: str = "gemini",
        timeout: float | None = None,
    ):
        if not settings.GEMINI_API_KEY:
            raise RuntimeError("Gemini API key is not configured.")

        http_options = {"api_version": "v1beta"}

        if timeout:
            # google-genai expects milliseconds.
            http_options["timeout"] = int(timeout * 1000)

        self.client = genai.Client(
            api_key=settings.GEMINI_API_KEY,
            http_options=types.HttpOptions(**http_options),
        )

        self.model = model or settings.GEMINI_MODEL
        self.label = label

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        messages: list[dict] | None = None,
        images: list[dict] | None = None,
        max_tokens: int | None = None,
    ) -> dict:

        start = time.perf_counter()

        try:
            response = await self.client.aio.models.generate_content(
                model=self.model,
                contents=_build_contents(prompt, messages, images),
                config=types.GenerateContentConfig(
                    system_instruction=system_prompt,
                    temperature=0.2,
                ),
            )

        except Exception as exc:
            raise RuntimeError(
                f"Gemini request failed: {type(exc).__name__}"
            ) from exc

        latency_ms = round(
            (time.perf_counter() - start) * 1000,
            2
        )

        answer = response.text

        if not answer:
            raise RuntimeError("Gemini returned an empty response.")

        usage = response.usage_metadata

        return {
            "answer": answer,
            "provider": self.label,
            "model": self.model,
            "latency_ms": latency_ms,
            "input_tokens": (
                usage.prompt_token_count if usage else None
            ),
            "output_tokens": (
                usage.candidates_token_count if usage else None
            ),
        }
