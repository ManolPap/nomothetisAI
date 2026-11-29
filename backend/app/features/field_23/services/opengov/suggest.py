"""Suggest OpenGov deliberations from extracted PDF header metadata."""

from __future__ import annotations

import logging
import re
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from typing import Any

from app.features.field_23.services.opengov.client import OpenGovApiError, OpenGovClient
from app.features.field_23.services.opengov.header_extract import (
    build_search_queries,
    normalize_organization_label,
)

logger = logging.getLogger(__name__)

_ARCHIVE_TITLE_PREFIX_RE = re.compile(
    r"^δημόσια ηλεκτρονική διαβούλευση για το σχέδιο νόμου(?: του υπουργείου[^«\"]*)?"
    r"(?:\s+με τίτλο)?\s*[:：]?\s*",
    flags=re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class MatchedOrganization:
    site_id: int
    name: str
    score: float


@dataclass(frozen=True, slots=True)
class DeliberationCandidate:
    post_id: int
    site_id: int
    title: str
    site_name: str | None
    permalink: str | None
    score: float
    source: str
    archive_site_slug: str | None = None


def _fold(text: str) -> str:
    normalized = unicodedata.normalize("NFKD", text)
    without_marks = "".join(ch for ch in normalized if not unicodedata.combining(ch))
    return re.sub(r"\s+", " ", without_marks).strip().casefold()


def _token_set(text: str) -> set[str]:
    tokens = re.findall(r"[0-9a-zα-ωάέήίόύώϊϋΐΰ]+", _fold(text))
    return {token for token in tokens if len(token) > 2}


def _normalize_title_for_match(title: str) -> str:
    cleaned = re.sub(r"\s+", " ", title).strip(" «»\"“”")
    cleaned = _ARCHIVE_TITLE_PREFIX_RE.sub("", _fold(cleaned))
    # Unfolding already casefolded; rebuild a comparable string from original lightly.
    stripped = _ARCHIVE_TITLE_PREFIX_RE.sub("", re.sub(r"\s+", " ", title).strip())
    return stripped.strip(" «»\"“”.")


def similarity_score(a: str, b: str) -> float:
    if not a or not b:
        return 0.0
    a_n = _normalize_title_for_match(a)
    b_n = _normalize_title_for_match(b)
    seq = SequenceMatcher(None, _fold(a_n), _fold(b_n)).ratio()
    ta, tb = _token_set(a_n), _token_set(b_n)
    if not ta or not tb:
        jaccard = 0.0
    else:
        jaccard = len(ta & tb) / len(ta | tb)
    return 0.55 * seq + 0.45 * jaccard


def match_organization(
    organization_raw: str | None,
    organizations: list[dict[str, Any]],
) -> MatchedOrganization | None:
    if not organization_raw:
        return None

    needle = normalize_organization_label(organization_raw)
    best: MatchedOrganization | None = None
    for org in organizations:
        name = str(org.get("name") or "").strip()
        site_id_raw = org.get("site_id")
        if not name or site_id_raw is None:
            continue
        try:
            site_id = int(site_id_raw)
        except (TypeError, ValueError):
            continue
        score = similarity_score(needle, name)
        if _fold(needle) == _fold(name):
            score = 1.0
        if best is None or score > best.score:
            best = MatchedOrganization(site_id=site_id, name=name, score=score)

    if best is None or best.score < 0.45:
        return None
    return best


def _as_candidate(
    raw: dict[str, Any],
    *,
    pdf_title: str | None,
    source: str,
    fallback_site_id: int | None = None,
    fallback_site_name: str | None = None,
) -> DeliberationCandidate | None:
    raw_id = raw.get("id")
    if raw_id is None:
        return None
    try:
        post_id = int(raw_id)
    except (TypeError, ValueError):
        return None

    site_id_raw = raw.get("site_id")
    if site_id_raw is None:
        site_id = fallback_site_id if fallback_site_id is not None else 0
    else:
        try:
            site_id = int(site_id_raw)
        except (TypeError, ValueError):
            site_id = fallback_site_id if fallback_site_id is not None else 0

    title = str(raw.get("title") or "").strip()
    if not title:
        return None
    score = similarity_score(pdf_title or "", title) if pdf_title else 0.0
    permalink = raw.get("permalink")
    site_name = raw.get("site_name") or fallback_site_name
    archive_site_slug = raw.get("archive_site_slug")
    return DeliberationCandidate(
        post_id=post_id,
        site_id=site_id,
        title=title,
        site_name=str(site_name) if site_name else None,
        permalink=str(permalink) if permalink else None,
        score=score,
        source=source,
        archive_site_slug=str(archive_site_slug) if archive_site_slug else None,
    )


_SOURCE_RANK = {"search": 3, "subsite": 2, "archive": 1}


def _prefer_candidate(
    existing: DeliberationCandidate | None,
    candidate: DeliberationCandidate,
) -> DeliberationCandidate:
    if existing is None:
        return candidate
    if candidate.score != existing.score:
        return candidate if candidate.score > existing.score else existing
    candidate_rank = _SOURCE_RANK.get(candidate.source, 0)
    existing_rank = _SOURCE_RANK.get(existing.source, 0)
    if candidate_rank != existing_rank:
        return candidate if candidate_rank > existing_rank else existing
    if existing.site_id == 0 and candidate.site_id != 0:
        return candidate
    return existing


def _merge_candidates(candidates: list[DeliberationCandidate]) -> list[DeliberationCandidate]:
    """One row per deliberation, regardless of search / subsite / archive source."""
    best_by_id: dict[tuple[int, int], DeliberationCandidate] = {}
    for candidate in candidates:
        key = (candidate.site_id, candidate.post_id)
        best_by_id[key] = _prefer_candidate(best_by_id.get(key), candidate)

    best_by_permalink: dict[str, DeliberationCandidate] = {}
    without_permalink: list[DeliberationCandidate] = []
    for candidate in best_by_id.values():
        if candidate.permalink:
            best_by_permalink[candidate.permalink] = _prefer_candidate(
                best_by_permalink.get(candidate.permalink), candidate
            )
        else:
            without_permalink.append(candidate)

    merged = list(best_by_permalink.values())
    used_ids = {(item.site_id, item.post_id) for item in merged}
    for candidate in without_permalink:
        key = (candidate.site_id, candidate.post_id)
        if key not in used_ids:
            merged.append(candidate)
    return sorted(merged, key=lambda item: item.score, reverse=True)


def _rank_candidates(
    candidates: list[DeliberationCandidate],
    *,
    min_score: float = 0.35,
    max_candidates: int = 5,
) -> list[DeliberationCandidate]:
    return [item for item in _merge_candidates(candidates) if item.score >= min_score][
        :max_candidates
    ]


def _collect_live_candidates(
    api: OpenGovClient,
    *,
    queries: list[str],
    pdf_title: str | None,
    site_id: int | None,
) -> list[DeliberationCandidate]:
    collected: list[DeliberationCandidate] = []
    for query in queries:
        if site_id is not None:
            for raw in api.search_deliberations(query, site_id=site_id, per_page=10):
                candidate = _as_candidate(raw, pdf_title=pdf_title, source="search")
                if candidate:
                    collected.append(candidate)
        for raw in api.search_deliberations(query, site_id=None, per_page=10):
            candidate = _as_candidate(raw, pdf_title=pdf_title, source="search")
            if not candidate:
                continue
            if site_id is not None and candidate.site_id != site_id:
                candidate = DeliberationCandidate(
                    post_id=candidate.post_id,
                    site_id=candidate.site_id,
                    title=candidate.title,
                    site_name=candidate.site_name,
                    permalink=candidate.permalink,
                    score=candidate.score * 0.75,
                    source=candidate.source,
                    archive_site_slug=candidate.archive_site_slug,
                )
            collected.append(candidate)

    if site_id is not None:
        for raw in api.list_subsite_posts(site_id, per_page=50):
            candidate = _as_candidate(raw, pdf_title=pdf_title, source="subsite")
            if candidate:
                collected.append(candidate)
    return collected


def _collect_archive_candidates(
    api: OpenGovClient,
    *,
    queries: list[str],
    pdf_title: str | None,
    site_id: int | None,
    site_name: str | None,
) -> list[DeliberationCandidate]:
    collected: list[DeliberationCandidate] = []
    for query in queries:
        for raw in api.search_archive_posts(query, per_page=10):
            candidate = _as_candidate(
                raw,
                pdf_title=pdf_title,
                source="archive",
                fallback_site_id=site_id,
                fallback_site_name=site_name,
            )
            if candidate:
                collected.append(candidate)
    return collected


def suggest_deliberations_from_header(
    *,
    organization_raw: str | None,
    title_raw: str | None,
    client: OpenGovClient | None = None,
    max_candidates: int = 5,
) -> dict[str, Any]:
    api = client or OpenGovClient()
    org_error: str | None = None
    matched_org: MatchedOrganization | None = None
    try:
        organizations = api.list_organizations()
        matched_org = match_organization(organization_raw, organizations)
    except OpenGovApiError as exc:
        org_error = str(exc)

    search_error: str | None = None
    archive_error: str | None = None

    queries = build_search_queries(title_raw or "")
    site_id = matched_org.site_id if matched_org else None
    site_name = matched_org.name if matched_org else None

    live: list[DeliberationCandidate] = []
    try:
        live = _collect_live_candidates(
            api,
            queries=queries,
            pdf_title=title_raw,
            site_id=site_id,
        )
    except OpenGovApiError as exc:
        search_error = str(exc)
        logger.warning("opengov.suggest_failed err=%s", exc)

    ranked = _rank_candidates(live, max_candidates=max_candidates)

    # archive.opengov.gr is fallback only — skip it when the live API already matched.
    if not ranked:
        try:
            archive = _collect_archive_candidates(
                api,
                queries=queries,
                pdf_title=title_raw,
                site_id=site_id,
                site_name=site_name,
            )
            ranked = _rank_candidates(archive, max_candidates=max_candidates)
        except OpenGovApiError as exc:
            archive_error = str(exc)
            logger.warning("opengov.archive_suggest_failed err=%s", exc)
    return {
        "organization_raw": organization_raw,
        "title_raw": title_raw,
        "matched_organization": (
            {
                "site_id": matched_org.site_id,
                "name": matched_org.name,
                "score": round(matched_org.score, 4),
            }
            if matched_org
            else None
        ),
        "candidates": [
            {
                "post_id": item.post_id,
                "site_id": item.site_id,
                "title": item.title,
                "site_name": item.site_name,
                "permalink": item.permalink,
                "score": round(item.score, 4),
                "source": item.source,
                "archive_site_slug": item.archive_site_slug,
            }
            for item in ranked
        ],
        "warnings": [msg for msg in (org_error, search_error, archive_error) if msg],
    }
