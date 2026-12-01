"""Turn uploaded files into numbered "pages" of text.

PDF pages map 1:1. Each Excel sheet becomes one page, rendered as tab-separated rows
prefixed with the row number, so the LLM can cite "page 2" and the reviewer sees the sheet.
"""

import io
from dataclasses import dataclass
from datetime import date, datetime

PDF_TYPES = {"application/pdf"}
EXCEL_TYPES = {
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "application/vnd.ms-excel.sheet.macroEnabled.12",
}
XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class UnsupportedFileError(ValueError):
    pass


@dataclass
class ParsedPage:
    number: int
    label: str
    text: str


def detect_content_type(filename: str, data: bytes) -> str:
    lower = filename.lower()
    if data.startswith(b"%PDF"):
        return "application/pdf"
    if data.startswith(b"PK") and lower.endswith((".xlsx", ".xlsm")):
        return XLSX_TYPE
    raise UnsupportedFileError("Only PDF and Excel (.xlsx/.xlsm) reports are supported")


def parse_document(data: bytes, content_type: str) -> list[ParsedPage]:
    if content_type in PDF_TYPES:
        return _parse_pdf(data)
    if content_type in EXCEL_TYPES:
        return _parse_excel(data)
    raise UnsupportedFileError(f"Unsupported content type {content_type}")


def _parse_pdf(data: bytes) -> list[ParsedPage]:
    import pdfplumber

    pages = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for i, page in enumerate(pdf.pages, start=1):
            text = page.extract_text(layout=False) or ""
            pages.append(ParsedPage(number=i, label=f"Page {i}", text=text.strip()))
    if not any(p.text for p in pages):
        raise UnsupportedFileError("PDF has no extractable text (scanned PDFs need OCR)")
    return pages


def _fmt_cell(value, number_format: str | None = None) -> str:
    if value is None:
        return ""
    if isinstance(value, int | float) and number_format and "%" in number_format:
        # Excel stores 34.5% as 0.345; show what the user sees in Excel.
        return f"{value * 100:.6g}%"
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, float):
        return f"{value:.6g}" if abs(value) < 1e15 else str(value)
    return str(value).strip()


def _parse_excel(data: bytes) -> list[ParsedPage]:
    import openpyxl

    wb = openpyxl.load_workbook(io.BytesIO(data), data_only=True, read_only=True)
    pages = []
    for i, ws in enumerate(wb.worksheets, start=1):
        lines = []
        for row_idx, row in enumerate(ws.iter_rows(), start=1):
            cells = [_fmt_cell(c.value, getattr(c, "number_format", None)) for c in row]
            while cells and not cells[-1]:
                cells.pop()
            if cells:
                lines.append(f"R{row_idx}\t" + "\t".join(cells))
        pages.append(ParsedPage(number=i, label=f"Sheet: {ws.title}", text="\n".join(lines)))
    wb.close()
    if not any(p.text for p in pages):
        raise UnsupportedFileError("Workbook is empty")
    return pages
