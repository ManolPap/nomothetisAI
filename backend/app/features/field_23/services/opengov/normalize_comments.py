"""Normalize OpenGov comment payloads into StoredLegislativeComment."""

from __future__ import annotations

import re
from typing import Any

from app.features.field_23.schemas import StoredLegislativeComment
from app.features.field_23.services.opengov.client import strip_html

_ARTICLE_NUMBER_RE = re.compile(
    r"\b(?:άρθρο|αρθρο|article)\s*([0-9]+)\b",
    flags=re.IGNORECASE,
)
_ARTICLES_RANGE_RE = re.compile(
    r"\b(?:άρθρα|αρθρα|articles)\s*([0-9]+)\s*[-–—]\s*([0-9]+)\b",
    flags=re.IGNORECASE,
)
_MAX_RANGE_SPAN = 120


def extract_article_numbers(article_title: str) -> list[str]:
    """
    Resolve target article number(s) from OpenGov `article_title`.

    - Singular «Άρθρο N»
    - Range «Άρθρα X-Y» (common on live OpenGov part headings) → expand to each N
    """
    normalized = article_title.strip()
    if not normalized:
        return []

    singular = _ARTICLE_NUMBER_RE.search(normalized)
    if singular:
        return [singular.group(1)]

    ranged = _ARTICLES_RANGE_RE.search(normalized)
    if ranged:
        start = int(ranged.group(1))
        end = int(ranged.group(2))
        if start > end:
            start, end = end, start
        if end - start > _MAX_RANGE_SPAN:
            return []
        return [str(n) for n in range(start, end + 1)]

    return []


def extract_article_number(article_title: str) -> str:
    """Backward-compatible single-number helper (first match only)."""
    numbers = extract_article_numbers(article_title)
    return numbers[0] if numbers else ""


def normalize_opengov_comment(raw: dict[str, Any]) -> list[StoredLegislativeComment]:
    comment_id = str(raw.get("id") or "").strip()
    text = strip_html(str(raw.get("content") or ""))
    if not comment_id or not text:
        return []

    article_title = str(raw.get("article_title") or "").strip()
    article_numbers = extract_article_numbers(article_title)
    author = str(raw.get("author") or "").strip() or None

    if not article_numbers:
        return [
            StoredLegislativeComment(
                id=comment_id,
                target_article_number="",
                text=text,
                participant=author,
            )
        ]

    return [
        StoredLegislativeComment(
            id=comment_id,
            target_article_number=article_number,
            text=text,
            participant=author,
        )
        for article_number in article_numbers
    ]


def normalize_opengov_comments(
    raw_comments: list[dict[str, Any]],
) -> tuple[StoredLegislativeComment, ...]:
    # Key by (id, article) so range expansion keeps one row per article.
    by_key: dict[tuple[str, str], StoredLegislativeComment] = {}
    for raw in raw_comments:
        for comment in normalize_opengov_comment(raw):
            by_key[(comment.id, comment.target_article_number)] = comment
    return tuple(sorted(by_key.values(), key=lambda c: (c.id, c.target_article_number)))
