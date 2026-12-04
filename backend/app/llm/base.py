from typing import Protocol, TypedDict


class ChatMessage(TypedDict):
    """One earlier conversation turn. role is "user" or "assistant"."""

    role: str
    content: str


class ImageInput(TypedDict):
    """Raw bytes of an image or PDF sent to a vision-capable provider."""

    mime_type: str
    data: bytes


class LLMProvider(Protocol):

    async def generate(
        self,
        prompt: str,
        system_prompt: str | None = None,
        messages: list[ChatMessage] | None = None,
        images: list[ImageInput] | None = None,
    ) -> dict:
        ...


def build_chat_messages(
    prompt: str,
    system_prompt: str | None = None,
    messages: list[ChatMessage] | None = None,
) -> list[dict]:
    """
    Build an OpenAI-style message list:
    system prompt, earlier turns (oldest first), then the new prompt.

    Roles other than user/assistant and empty turns are dropped so that
    stored history can never inject a system message.
    """

    built: list[dict] = []

    if system_prompt:
        built.append({"role": "system", "content": system_prompt})

    for turn in messages or []:
        role = str(turn.get("role") or "").strip().lower()
        content = str(turn.get("content") or "").strip()

        if role not in {"user", "assistant"} or not content:
            continue

        built.append({"role": role, "content": content})

    built.append({"role": "user", "content": prompt})

    return built
