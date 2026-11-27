
from pathlib import Path


MAX_FILE_SIZE = 10 * 1024 * 1024

ALLOWED_MIME_TYPES = {
    ".pdf": {"application/pdf"},
    ".txt": {"text/plain"},
    ".docx": {
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    },
    ".pptx": {
        "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    },
    ".xlsx": {
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    },
    ".csv": {"text/csv", "application/csv", "application/vnd.ms-excel"},
    ".png": {"image/png"},
    ".jpg": {"image/jpeg"},
    ".jpeg": {"image/jpeg"},
    ".webp": {"image/webp"},
    ".tif": {"image/tiff"},
    ".tiff": {"image/tiff"},
    ".json": {"application/json", "text/json"},
    ".xml": {"application/xml", "text/xml"},
    ".html": {"text/html"},
    ".htm": {"text/html"},
}

ALLOWED_EXTENSIONS = set(ALLOWED_MIME_TYPES)


def _validate_signature(extension: str, content: bytes) -> None:
    if extension == ".pdf":
        if not content.startswith(b"%PDF-"):
            raise ValueError("Invalid PDF file signature.")

    elif extension in {".docx", ".pptx", ".xlsx"}:
        if not content.startswith(b"PK"):
            raise ValueError("Invalid Office document signature.")

    elif extension == ".png":
        if not content.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Invalid PNG file signature.")

    elif extension in {".jpg", ".jpeg"}:
        if not content.startswith(b"\xff\xd8\xff"):
            raise ValueError("Invalid JPEG file signature.")

    elif extension == ".webp":
        if (
            len(content) < 12
            or content[:4] != b"RIFF"
            or content[8:12] != b"WEBP"
        ):
            raise ValueError("Invalid WEBP file signature.")

    elif extension in {".tif", ".tiff"}:
        if content[:4] not in {
            b"II*\x00",
            b"MM\x00*",
            b"II+\x00",
            b"MM\x00+",
        }:
            raise ValueError("Invalid TIFF file signature.")


def validate_document(
    filename: str,
    mime_type: str,
    content: bytes,
) -> str:

    if not filename or not filename.strip():
        raise ValueError("Filename is required.")

    extension = Path(filename).suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise ValueError(
            "Unsupported file format. Supported: PDF, TXT, DOCX, "
            "PPTX, XLSX, CSV, PNG, JPG, WEBP, TIFF, JSON, XML and HTML."
        )

    if not content:
        raise ValueError("Empty files are not allowed.")

    if len(content) > MAX_FILE_SIZE:
        raise ValueError("Maximum file size is 10 MB.")

    normalized_mime = (mime_type or "").split(";")[0].strip().lower()

    allowed_mimes = ALLOWED_MIME_TYPES[extension]

    if normalized_mime not in allowed_mimes:
        raise ValueError(
            f"File MIME type does not match {extension}."
        )

    _validate_signature(extension, content)

    if extension in {".txt", ".csv", ".json", ".xml", ".html", ".htm"}:
        try:
            content.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise ValueError(
                "This file must use UTF-8 encoding."
            ) from exc

    return extension
