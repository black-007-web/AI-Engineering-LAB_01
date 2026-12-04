import asyncio
from io import BytesIO

from openpyxl import Workbook
from starlette.datastructures import Headers, UploadFile

from app.api.routes import documents
from app.services.document_extraction import extract_csv, extract_xlsx
from app.services.file_validation import validate_document


USER = {
    "id": "11111111-1111-1111-1111-111111111111",
    "access_token": "user-jwt",
}


def run(coroutine):
    return asyncio.run(coroutine)


def test_csv_upload_validates_and_processes_document(monkeypatch):
    calls = []

    async def create_record(token, payload):
        calls.append(("create", token, payload))

    async def upload(token, storage_path, content, mime_type):
        calls.append(("upload", token, storage_path, content, mime_type))

    async def update_record(token, document_id, payload):
        calls.append(("update", token, document_id, payload))

    async def process_document(**kwargs):
        calls.append(("process", kwargs))
        return 2

    monkeypatch.setattr(documents, "create_document_record", create_record)
    monkeypatch.setattr(documents, "upload_to_storage", upload)
    monkeypatch.setattr(documents, "update_document_record", update_record)
    monkeypatch.setattr(documents, "process_document", process_document)

    content = b"product,units\nwidget,3\n"
    file = UploadFile(
        filename="sales.csv",
        file=BytesIO(content),
        headers=Headers({"content-type": "text/csv"}),
    )

    response = run(documents.upload_document(file, USER))

    assert response["filename"] == "sales.csv"
    assert response["status"] == "ready"
    assert response["chunk_count"] == 2
    process_call = next(call[1] for call in calls if call[0] == "process")
    assert process_call["filename"] == "sales.csv"
    assert process_call["owner_id"] == USER["id"]


def test_csv_validator_and_extractor_accept_the_uploaded_format():
    content = b"product,units\nwidget,3\n"

    assert validate_document("sales.csv", "text/csv", content) == ".csv"
    pages = extract_csv(content)

    assert pages[0]["metadata"]["source_type"] == "csv"
    assert pages[0]["metadata"]["columns"] == ["product", "units"]
    assert "product: widget" in pages[0]["text"]


def test_xlsx_validator_and_extractor_accept_workbooks():
    workbook = Workbook()
    worksheet = workbook.active
    worksheet.title = "Sales"
    worksheet.append(["product", "units"])
    worksheet.append(["widget", 3])
    content_stream = BytesIO()
    workbook.save(content_stream)
    workbook.close()
    content = content_stream.getvalue()

    assert validate_document(
        "sales.xlsx",
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        content,
    ) == ".xlsx"
    pages = extract_xlsx(content)

    assert pages[0]["metadata"]["source_type"] == "xlsx"
    assert pages[0]["metadata"]["sheet_name"] == "Sales"
    assert "product: widget" in pages[0]["text"]
