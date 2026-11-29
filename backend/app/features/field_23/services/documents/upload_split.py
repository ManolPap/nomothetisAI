"""Read an uploaded law PDF and split into article dicts (+ header meta)."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import UploadFile

from app.features.field_23.services.documents.pdf import load_documents_from_pdf_bytes
from app.features.field_23.services.documents.split_text import extract_and_split_documents
from app.features.field_23.services.opengov.header_extract import (
    PdfHeaderMeta,
    extract_header_meta_from_text,
)


@dataclass(frozen=True, slots=True)
class SplitLawResult:
    articles: list[dict]
    header: PdfHeaderMeta


async def split_uploaded_law(law_pdf: UploadFile) -> SplitLawResult:
    file_bytes = await law_pdf.read()
    documents = load_documents_from_pdf_bytes(file_bytes)
    first_page = documents[0].page_content if documents else ""
    header = extract_header_meta_from_text(first_page)
    articles = extract_and_split_documents(documents)
    return SplitLawResult(articles=articles, header=header)
