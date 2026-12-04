import asyncio

import pytest

from app.services import vision_service


PREPARED = {
    "extension": ".png",
    "image": {"mime_type": "image/png", "data": b"png-bytes"},
}


def run_image(question="", mode="auto"):
    return asyncio.run(
        vision_service.handle_image(
            question=question,
            filename="diagram.png",
            mime_type="image/png",
            content=b"png-bytes",
            mode=mode,
        )
    )


@pytest.fixture
def vision(monkeypatch):
    monkeypatch.setattr(
        vision_service,
        "prepare_file",
        lambda *_args: PREPARED,
    )

    async def ocr(_filename, _content):
        return "Quarterly revenue: 42"

    monkeypatch.setattr(vision_service, "ocr_text", ocr)


def test_ocr_only_extracts_text_without_calling_a_model(vision, monkeypatch):
    async def unexpected_model_call(**_kwargs):
        raise AssertionError("OCR-only requests must not call an LLM")

    monkeypatch.setattr(
        vision_service,
        "generate_answer",
        unexpected_model_call,
    )

    response = run_image("Extract text from this image")

    assert response["route"] == "ocr"
    assert response["answer"] == "Quarterly revenue: 42"
    assert response["provider"] == "tesseract"


def test_visual_question_sends_the_file_to_vision_provider(
    vision,
    monkeypatch,
):
    calls = []

    async def generate(**kwargs):
        calls.append(kwargs)
        return {
            "answer": "The chart shows revenue increasing.",
            "provider": "gemini_vision",
            "model": "gemini-3.6-flash",
        }

    monkeypatch.setattr(vision_service, "generate_answer", generate)

    response = run_image("Explain this chart")

    assert response["route"] == "vision"
    assert calls[0]["images"] == [PREPARED["image"]]
    assert response["provider"] == "gemini_vision"
    assert response["analysis"]["degraded_to_ocr"] is False


def test_vision_failure_falls_back_to_ocr_text_and_groq(
    vision,
    monkeypatch,
):
    calls = []

    async def generate(**kwargs):
        calls.append(kwargs)

        if kwargs.get("images"):
            raise RuntimeError("vision unavailable")

        return {
            "answer": "OCR found quarterly revenue of 42.",
            "provider": "groq",
            "model": "test-model",
        }

    monkeypatch.setattr(vision_service, "generate_answer", generate)

    response = run_image("Explain this chart")

    assert response["analysis"]["degraded_to_ocr"] is True
    assert "Quarterly revenue: 42" in calls[1]["prompt"]
    assert response["provider"] == "groq"


def test_vision_rejects_csv_files():
    with pytest.raises(ValueError, match="Attach an image"):
        vision_service.prepare_file(
            "report.csv",
            "text/csv",
            b"sales\n42\n",
        )
