"""Extract ministry / draft-law title from the first page of a σχέδιο νόμου PDF."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PdfHeaderMeta:
    organization_raw: str | None
    title_raw: str | None


_QUOTED_TITLE = re.compile(
    r"[«\"“](.+?)[»\"”]",
    flags=re.DOTALL,
)
_STOP_AFTER_TITLE = re.compile(
    r"^(ΜΕΡΟΣ|ΚΕΦΑΛΑΙΟ|ΆΡΘΡΟ|ΑΡΘΡΟ)\b",
    flags=re.IGNORECASE,
)


def _fold(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    without_marks = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", without_marks).strip().casefold()


def normalize_organization_label(value: str) -> str:
    """Normalize genitive ministry labels for matching OpenGov organization names."""
    text = re.sub(r"\s+", " ", value).strip()
    text = re.sub(r"^ΥΠΟΥΡΓΕΙΟΥ\b", "ΥΠΟΥΡΓΕΙΟ", text, flags=re.IGNORECASE)
    text = re.sub(r"^ΤΟΥ\s+ΥΠΟΥΡΓΕΙΟΥ\b", "ΥΠΟΥΡΓΕΙΟ", text, flags=re.IGNORECASE)
    return text


def extract_header_meta_from_text(page_text: str) -> PdfHeaderMeta:
    """
    Parse common σχέδιο νόμου header:

        ΣΧΕΔΙΟ ΝΟΜΟΥ
        ΥΠΟΥΡΓΕΙΟΥ …
        ΜΕ ΤΙΤΛΟ
        «…τίτλος…»
    """
    lines = [re.sub(r"\s+", " ", line).strip() for line in page_text.splitlines()]
    lines = [line for line in lines if line]
    if not lines:
        return PdfHeaderMeta(organization_raw=None, title_raw=None)

    org: str | None = None
    title: str | None = None

    for index, line in enumerate(lines):
        folded = _fold(line)
        if folded == _fold("ΜΕ ΤΙΤΛΟ"):
            # Prefer quoted block spanning following lines.
            remainder = "\n".join(lines[index + 1 :])
            quoted = _QUOTED_TITLE.search(remainder)
            if quoted:
                title = re.sub(r"\s+", " ", quoted.group(1)).strip(" .")
            else:
                collected: list[str] = []
                for next_line in lines[index + 1 :]:
                    if _STOP_AFTER_TITLE.match(next_line):
                        break
                    collected.append(next_line.strip(" «»\"“”"))
                    if next_line.endswith((".»", "»", '."', '."')):
                        break
                title = re.sub(r"\s+", " ", " ".join(collected)).strip(" .") or None
            break

    for index, line in enumerate(lines):
        folded = _fold(line)
        if folded.startswith(_fold("ΣΧΕΔΙΟ ΝΟΜΟΥ")):
            # Organization is usually the next non-title line(s) before ΜΕ ΤΙΤΛΟ.
            org_parts: list[str] = []
            for next_line in lines[index + 1 :]:
                next_folded = _fold(next_line)
                if next_folded == _fold("ΜΕ ΤΙΤΛΟ"):
                    break
                if next_folded.startswith(_fold("ΣΧΕΔΙΟ")):
                    continue
                if _STOP_AFTER_TITLE.match(next_line):
                    break
                org_parts.append(next_line)
                # Typical headers put the ministry on one or two lines.
                if len(org_parts) >= 2:
                    break
            if org_parts:
                org = re.sub(r"\s+", " ", " ".join(org_parts)).strip()
            break

    if title is None:
        quoted = _QUOTED_TITLE.search(page_text)
        if quoted:
            title = re.sub(r"\s+", " ", quoted.group(1)).strip(" .")

    return PdfHeaderMeta(organization_raw=org, title_raw=title)


def build_search_queries(title: str, *, max_queries: int = 3) -> list[str]:
    """Build short OpenGov search queries from a long draft-law title."""
    cleaned = re.sub(r"\s+", " ", title).strip(" .«»\"“”")
    if not cleaned:
        return []

    queries: list[str] = []
    # First sentence / clause often matches OpenGov titles better than the full string.
    first_clause = re.split(r"[.·;]", cleaned, maxsplit=1)[0].strip()
    if first_clause:
        queries.append(first_clause[:140])

    words = cleaned.split()
    if len(words) > 8:
        queries.append(" ".join(words[:8]))
    if len(words) > 12:
        queries.append(" ".join(words[8:16]))

    # Deduplicate while preserving order.
    seen: set[str] = set()
    unique: list[str] = []
    for query in queries:
        key = _fold(query)
        if key in seen or len(query) < 8:
            continue
        seen.add(key)
        unique.append(query)
        if len(unique) >= max_queries:
            break
    return unique
