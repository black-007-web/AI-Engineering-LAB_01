
import csv
import io
import json
from pathlib import Path
from xml.etree import ElementTree

import pymupdf
import pytesseract

from PIL import Image, ImageOps
from bs4 import BeautifulSoup
from docx import Document
from pptx import Presentation
from openpyxl import load_workbook
from defusedxml import ElementTree as SafeElementTree


def _page(
    text: str,
    page_number: int | None = None,
    **metadata,
) -> dict:
    return {
        "page_number": page_number,
        "text": text,
        "metadata": metadata,
    }


def _ocr_image(image: Image.Image) -> str:
    try:
        pytesseract.get_tesseract_version()
    except Exception as exc:
        raise RuntimeError(
            "Tesseract OCR is not installed or is not available in PATH. "
            "Install Tesseract OCR to process image-based documents."
        ) from exc

    image = ImageOps.exif_transpose(image)
    image = image.convert("RGB")

    return pytesseract.image_to_string(
        image,
        config="--psm 3",
    ).strip()


def extract_pdf(content: bytes) -> list[dict]:
    pages = []

    with pymupdf.open(
        stream=content,
        filetype="pdf",
    ) as document:

        if document.is_encrypted:
            raise ValueError(
                "Password-protected PDFs are not supported."
            )

        if document.page_count == 0:
            raise ValueError("PDF contains no pages.")

        for page_index, page in enumerate(document):
            text = page.get_text("text").strip()
            extraction_method = "text"

            if not text:
                pixmap = page.get_pixmap(
                    matrix=pymupdf.Matrix(2, 2),
                    alpha=False,
                )

                image = Image.open(
                    io.BytesIO(pixmap.tobytes("png"))
                )

                text = _ocr_image(image)
                extraction_method = "ocr"

            if text:
                pages.append(
                    _page(
                        text,
                        page_number=page_index + 1,
                        source_type="pdf",
                        extraction_method=extraction_method,
                    )
                )

    if not pages:
        raise ValueError(
            "No readable text was found in this PDF."
        )

    return pages


def extract_txt(content: bytes) -> list[dict]:
    text = content.decode("utf-8-sig").strip()

    if not text:
        raise ValueError("TXT file contains no text.")

    return [
        _page(
            text,
            source_type="txt",
            extraction_method="text",
        )
    ]


def extract_docx(content: bytes) -> list[dict]:
    document = Document(io.BytesIO(content))

    blocks = []
    current_heading = None

    for paragraph in document.paragraphs:
        text = paragraph.text.strip()

        if not text:
            continue

        style_name = (
            paragraph.style.name
            if paragraph.style
            else ""
        )

        if style_name.lower().startswith("heading"):
            current_heading = text

        blocks.append({
            "text": text,
            "section_title": current_heading,
            "block_type": (
                "heading"
                if style_name.lower().startswith("heading")
                else "paragraph"
            ),
        })

    for table_index, table in enumerate(document.tables):
        for row_index, row in enumerate(table.rows):
            values = [
                cell.text.strip()
                for cell in row.cells
            ]

            if any(values):
                blocks.append({
                    "text": " | ".join(values),
                    "section_title": current_heading,
                    "block_type": "table_row",
                    "table_index": table_index,
                    "row_index": row_index,
                })

    if not blocks:
        raise ValueError("DOCX file contains no readable content.")

    return [
         _page(
        "\n\n".join(
            (
                f"[{block['section_title']}]\n"
                if block.get("section_title")
                and block["block_type"] != "heading"
                else ""
            ) + block["text"]
            for block in blocks
        ),
        source_type="docx",
        extraction_method="text",
    )
    ]


def extract_pptx(content: bytes) -> list[dict]:
    presentation = Presentation(io.BytesIO(content))
    pages = []

    for slide_number, slide in enumerate(
        presentation.slides,
        start=1,
    ):
        elements = []

        for shape in slide.shapes:
            if not shape.has_text_frame:
                continue

            text = shape.text.strip()

            if text:
                elements.append(text)

            if shape.has_table:
                for row in shape.table.rows:
                    values = [
                        cell.text.strip()
                        for cell in row.cells
                    ]

                    elements.append(" | ".join(values))

        text = "\n".join(elements).strip()

        if text:
            pages.append(
                _page(
                    text,
                    page_number=slide_number,
                    source_type="pptx",
                    slide_number=slide_number,
                )
            )

    if not pages:
        raise ValueError("PPTX file contains no readable text.")

    return pages


def extract_xlsx(content: bytes) -> list[dict]:
    workbook = load_workbook(
        io.BytesIO(content),
        read_only=True,
        data_only=True,
    )

    pages = []

    try:
        for worksheet in workbook.worksheets:
            headers = None
            batch = []
            first_row = None
            last_row = None

            for row_number, row in enumerate(
                worksheet.iter_rows(values_only=True),
                start=1,
            ):
                values = [
                    "" if value is None else str(value).strip()
                    for value in row
                ]

                if not any(values):
                    continue

                if headers is None:
                    headers = values
                    continue

                if first_row is None:
                    first_row = row_number

                last_row = row_number

                record = " | ".join(
                    f"{headers[index] if index < len(headers) and headers[index] else f'Column {index + 1}'}: {value}"
                    for index, value in enumerate(values)
                    if value
                )

                if record:
                    batch.append(record)

                if len(batch) >= 20:
                    pages.append(
                        _page(
                            "\n".join(batch),
                            source_type="xlsx",
                            sheet_name=worksheet.title,
                            row_start=first_row,
                            row_end=last_row,
                        )
                    )

                    batch = []
                    first_row = None
                    last_row = None

            if batch:
                pages.append(
                    _page(
                        "\n".join(batch),
                        source_type="xlsx",
                        sheet_name=worksheet.title,
                        row_start=first_row,
                        row_end=last_row,
                    )
                )

    finally:
        workbook.close()

    if not pages:
        raise ValueError("XLSX file contains no readable records.")

    return pages


def extract_csv(content: bytes) -> list[dict]:
    text = content.decode("utf-8-sig")

    reader = csv.reader(io.StringIO(text))

    rows = list(reader)

    if len(rows) < 2:
        raise ValueError(
            "CSV must contain a header and at least one data row."
        )

    headers = [
        value.strip()
        for value in rows[0]
    ]

    if not any(headers):
        raise ValueError("CSV header row is empty.")

    pages = []
    batch = []
    batch_start = 2
    batch_end = 1

    for row_number, row in enumerate(rows[1:], start=2):
        if not any(value.strip() for value in row):
            continue

        record = " | ".join(
            f"{headers[index] if index < len(headers) and headers[index] else f'Column {index + 1}'}: {value.strip()}"
            for index, value in enumerate(row)
            if value.strip()
        )

        if not record:
            continue

        if not batch:
            batch_start = row_number

        batch.append(record)
        batch_end = row_number

        if len(batch) >= 20:
            pages.append(
                _page(
                    "\n".join(batch),
                    source_type="csv",
                    columns=headers,
                    row_start=batch_start,
                    row_end=batch_end,
                )
            )

            batch = []

    if batch:
        pages.append(
            _page(
                "\n".join(batch),
                source_type="csv",
                columns=headers,
                row_start=batch_start,
                row_end=batch_end,
            )
        )

    if not pages:
        raise ValueError("CSV contains no readable data rows.")

    return pages


def extract_image(content: bytes) -> list[dict]:
    try:
        image = Image.open(io.BytesIO(content))
        image.verify()

        image = Image.open(io.BytesIO(content))
        text = _ocr_image(image)

    except RuntimeError:
        raise

    except Exception as exc:
        raise ValueError("Unable to read image file.") from exc

    if not text:
        raise ValueError(
            "No readable text was found in this image."
        )

    return [
        _page(
            text,
            source_type="image",
            extraction_method="ocr",
            image_format=image.format,
            image_width=image.width,
            image_height=image.height,
        )
    ]


def _flatten_json(value, prefix=""):
    lines = []

    if isinstance(value, dict):
        for key, item in value.items():
            path = f"{prefix}.{key}" if prefix else str(key)
            lines.extend(_flatten_json(item, path))

    elif isinstance(value, list):
        for index, item in enumerate(value):
            path = f"{prefix}[{index}]"
            lines.extend(_flatten_json(item, path))

    else:
        lines.append(
            f"{prefix}: {value}"
        )

    return lines


def extract_json(content: bytes) -> list[dict]:
    try:
        data = json.loads(content.decode("utf-8-sig"))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ValueError("Invalid JSON file.") from exc

    lines = _flatten_json(data)

    if not lines:
        raise ValueError("JSON file contains no readable data.")

    text = "\n".join(lines)

    return [
        _page(
            text,
            source_type="json",
            extraction_method="structured",
        )
    ]


def extract_xml(content: bytes) -> list[dict]:
    try:
        root = SafeElementTree.fromstring(content)
    except Exception as exc:
        raise ValueError("Invalid XML file.") from exc

    lines = []

    for element in root.iter():
        value = (element.text or "").strip()

        if value:
            lines.append(
                f"{element.tag}: {value}"
            )

        for key, attribute_value in element.attrib.items():
            lines.append(
                f"{element.tag}.{key}: {attribute_value}"
            )

    if not lines:
        raise ValueError("XML file contains no readable data.")

    return [
        _page(
            "\n".join(lines),
            source_type="xml",
            extraction_method="structured",
        )
    ]


def extract_html(content: bytes) -> list[dict]:
    soup = BeautifulSoup(
        content.decode("utf-8-sig"),
        "html.parser",
    )

    for element in soup([
        "script",
        "style",
        "noscript",
        "svg",
    ]):
        element.decompose()

    title = (
        soup.title.get_text(" ", strip=True)
        if soup.title
        else None
    )

    sections = []

    for element in soup.find_all(
        ["h1", "h2", "h3", "h4", "p", "li"]
    ):
        text = element.get_text(" ", strip=True)

        if text:
            sections.append(text)

    if not sections:
        text = soup.get_text("\n", strip=True)
    else:
        text = "\n\n".join(sections)

    if not text.strip():
        raise ValueError("HTML file contains no readable content.")

    return [
        _page(
            text,
            source_type="html",
            document_title=title,
            extraction_method="text",
        )
    ]


def extract_document(
    filename: str,
    content: bytes,
) -> list[dict]:

    extension = Path(filename).suffix.lower()

    extractors = {
        ".pdf": extract_pdf,
        ".txt": extract_txt,
        ".docx": extract_docx,
        ".pptx": extract_pptx,
        ".xlsx": extract_xlsx,
        ".csv": extract_csv,
        ".png": extract_image,
        ".jpg": extract_image,
        ".jpeg": extract_image,
        ".webp": extract_image,
        ".tif": extract_image,
        ".tiff": extract_image,
        ".json": extract_json,
        ".xml": extract_xml,
        ".html": extract_html,
        ".htm": extract_html,
    }

    extractor = extractors.get(extension)

    if extractor is None:
        raise ValueError("Unsupported document format.")

    return extractor(content)
