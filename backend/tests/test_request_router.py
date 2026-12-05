import pytest

from app.services.request_router import (
    ROUTE_CHAT,
    ROUTE_CSV,
    ROUTE_HISTORY,
    ROUTE_OCR,
    ROUTE_RAG,
    ROUTE_VISION,
    classify_request,
)


@pytest.mark.parametrize(
    "question",
    ["Hello, how are you?", "hi", "thanks!", "Who are you?"],
)
def test_greetings_go_to_chat(question):
    assert classify_request(question).route == ROUTE_CHAT


def test_document_question_goes_to_rag():
    decision = classify_request("Explain my uploaded document")
    assert decision.route == ROUTE_RAG


def test_no_indexed_documents_falls_back_to_chat():
    decision = classify_request(
        "What is a transformer?", has_documents=False
    )
    assert decision.route == ROUTE_CHAT


@pytest.mark.parametrize(
    "question",
    [
        "What did I ask earlier?",
        "What did I say before about pricing?",
        "Remind me what we discussed earlier",
    ],
)
def test_history_questions(question):
    assert classify_request(question).route == ROUTE_HISTORY


@pytest.mark.parametrize(
    "question",
    [
        "Calculate total sales from my CSV",
        "What is the average order value?",
        "How many rows have status refunded?",
        "Compare these two datasets",
    ],
)
def test_csv_calculations_use_pandas(question):
    assert classify_request(question, has_csv=True).route == ROUTE_CSV


def test_non_calculation_csv_question_uses_rag():
    decision = classify_request(
        "What is this dataset about?", has_csv=True
    )
    assert decision.route == ROUTE_RAG


def test_calculation_words_without_csv_do_not_trigger_pandas():
    decision = classify_request("Calculate the total in my report")
    assert decision.route == ROUTE_RAG


@pytest.mark.parametrize(
    "question",
    [
        "Extract text from this image",
        "Please transcribe the text",
        "OCR this",
        "What does it say?",
        "",
    ],
)
def test_plain_text_extraction_uses_ocr(question):
    decision = classify_request(question, has_image=True)
    assert decision.route == ROUTE_OCR


@pytest.mark.parametrize(
    "question",
    [
        "Explain this complicated diagram",
        "Interpret this chart",
        "What trend does this graph show?",
        "Describe the architecture in this screenshot",
        "Extract the text and explain the diagram",
    ],
)
def test_visual_understanding_uses_gemini(question):
    decision = classify_request(question, has_image=True)
    assert decision.route == ROUTE_VISION


def test_image_takes_priority_over_csv_and_history():
    decision = classify_request(
        "What did I ask earlier about this chart?",
        has_image=True,
        has_csv=True,
    )
    assert decision.route == ROUTE_VISION


@pytest.mark.parametrize("question", [
    "top poor performance of 3 salesperson to give a concern",
    "which region manager should i fire? list me 3",
    "who are the weakest products",
    "best performing branch",
])
def test_vague_performance_questions_run_on_the_spreadsheet(question):
    decision = classify_request(question, has_csv=True)
    assert decision.route == "csv"


def test_performance_words_without_a_spreadsheet_stay_chat():
    assert classify_request("best way to learn python",
                            has_csv=True).route != "csv"
    assert classify_request("which region manager should i fire",
                            has_csv=False).route == "chat"
