from __future__ import annotations

import json
import logging
from functools import lru_cache
from pathlib import Path

from pydantic import TypeAdapter

from app.features.field_23.schemas import StoredLegislativeComment
from app.features.field_23.services.opengov.client import OpenGovApiError, OpenGovClient
from app.features.field_23.services.opengov.normalize_comments import normalize_opengov_comments

logger = logging.getLogger(__name__)

_FIELD_23_ROOT = Path(__file__).resolve().parent.parent.parent
_COMMENTS_FILE = _FIELD_23_ROOT / "data" / "legislative_comments.json"


class CommentsUnavailableError(RuntimeError):
    """Raised when comments cannot be loaded for the requested deliberation."""


@lru_cache(maxsize=1)
def load_static_legislative_comments() -> tuple[StoredLegislativeComment, ...]:
    """Legacy fallback: comments from JSON export (prototype / archive)."""
    if not _COMMENTS_FILE.is_file():
        return ()
    raw = json.loads(_COMMENTS_FILE.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        return ()
    adapter = TypeAdapter(list[StoredLegislativeComment])
    return tuple(adapter.validate_python(raw))


# Backward-compatible alias used by older call sites / tests.
load_stored_legislative_comments = load_static_legislative_comments


@lru_cache(maxsize=8)
def load_opengov_legislative_comments(
    post_id: int,
    site_id: int,
) -> tuple[StoredLegislativeComment, ...]:
    """Fetch + normalize all comments for a live OpenGov deliberation."""
    client = OpenGovClient()
    try:
        raw = client.list_all_post_comments(post_id, site_id, per_page=100)
    except OpenGovApiError as exc:
        raise CommentsUnavailableError(
            f"Αποτυχία φόρτωσης σχολίων από OpenGov (post_id={post_id}, site_id={site_id})."
        ) from exc
    comments = normalize_opengov_comments(raw)
    logger.info(
        "field_23.comments.loaded source=opengov post_id=%s site_id=%s count=%s",
        post_id,
        site_id,
        len(comments),
    )
    return comments


def load_legislative_comments(
    *,
    post_id: int | None = None,
    site_id: int | None = None,
    archive_site_slug: str | None = None,
) -> tuple[StoredLegislativeComment, ...]:
    """
    Resolve comments for attribution / report.

    - Live deliberation (`post_id` + `site_id`, no archive slug): OpenGov API.
    - Archive: not supported yet via API → clear error.
    - No deliberation ref: static JSON fallback (legacy prototype).
    """
    if archive_site_slug:
        raise CommentsUnavailableError(
            "Τα σχόλια αρχειοθετημένων διαβουλεύσεων (archive.opengov.gr) "
            "δεν υποστηρίζονται ακόμη μέσω API. Επιλέξτε live διαβούλευση."
        )

    if post_id is not None and site_id is not None:
        return load_opengov_legislative_comments(post_id, site_id)

    return load_static_legislative_comments()
