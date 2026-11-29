"""Thin OpenGov Public API + archive.opengov.gr WP REST helpers."""

from __future__ import annotations

import logging
import re
from html import unescape
from typing import Any

import requests  # type: ignore[import-untyped]

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://opengov.gr/wp-json/opengov/v1"
DEFAULT_ARCHIVE_WP_BASE_URL = "https://archive.opengov.gr/wp-json/wp/v2"
DEFAULT_TIMEOUT_S = 25.0

_ARCHIVE_DELIB_LINK_RE = re.compile(
    r"https?://archive\.opengov\.gr/([a-z0-9_-]+)/\?p=(\d+)",
    flags=re.IGNORECASE,
)
_HTML_TAG_RE = re.compile(r"<[^>]+>")


class OpenGovApiError(RuntimeError):
    """Raised when OpenGov API requests fail."""


def strip_html(value: str) -> str:
    return unescape(_HTML_TAG_RE.sub("", value)).replace("\xa0", " ").strip()


class OpenGovClient:
    def __init__(
        self,
        base_url: str = DEFAULT_BASE_URL,
        archive_wp_base_url: str = DEFAULT_ARCHIVE_WP_BASE_URL,
        timeout_s: float = DEFAULT_TIMEOUT_S,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.archive_wp_base_url = archive_wp_base_url.rstrip("/")
        self.timeout_s = timeout_s

    def _get(self, url: str, params: dict[str, Any] | None = None) -> Any:
        try:
            response = requests.get(
                url,
                params=params,
                timeout=self.timeout_s,
                headers={
                    "Accept": "application/json",
                    "User-Agent": "nomothetisAI-field23/1.0",
                },
            )
            response.raise_for_status()
            return response.json()
        except requests.RequestException as exc:
            logger.warning("opengov.request_failed url=%s err=%s", url, exc)
            raise OpenGovApiError(f"OpenGov request failed: {url}") from exc

    def _get_path(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return self._get(f"{self.base_url}/{path.lstrip('/')}", params=params)

    def _get_with_headers(
        self,
        path: str,
        params: dict[str, Any] | None = None,
    ) -> tuple[Any, dict[str, str]]:
        url = f"{self.base_url}/{path.lstrip('/')}"
        try:
            response = requests.get(
                url,
                params=params,
                timeout=self.timeout_s,
                headers={
                    "Accept": "application/json",
                    "User-Agent": "nomothetisAI-field23/1.0",
                },
            )
            response.raise_for_status()
            headers = {k.lower(): v for k, v in response.headers.items()}
            return response.json(), headers
        except requests.RequestException as exc:
            logger.warning("opengov.request_failed url=%s err=%s", url, exc)
            raise OpenGovApiError(f"OpenGov request failed: {url}") from exc

    def list_organizations(self) -> list[dict[str, Any]]:
        data = self._get_path("organizations")
        return data if isinstance(data, list) else []

    def list_post_comments_page(
        self,
        post_id: int,
        site_id: int,
        *,
        page: int = 1,
        per_page: int = 100,
    ) -> tuple[list[dict[str, Any]], int]:
        data, headers = self._get_with_headers(
            f"post/{post_id}/comments",
            params={"site_id": site_id, "page": page, "per_page": per_page},
        )
        items = data if isinstance(data, list) else []
        try:
            total_pages = max(1, int(headers.get("x-wp-totalpages", "1")))
        except ValueError:
            total_pages = 1
        return items, total_pages

    def list_all_post_comments(
        self,
        post_id: int,
        site_id: int,
        *,
        per_page: int = 100,
        max_pages: int = 200,
    ) -> list[dict[str, Any]]:
        """Fetch all approved comments for a deliberation (paginated)."""
        page = 1
        collected: list[dict[str, Any]] = []
        while page <= max_pages:
            items, total_pages = self.list_post_comments_page(
                post_id,
                site_id,
                page=page,
                per_page=per_page,
            )
            if not items:
                break
            collected.extend(items)
            if page >= total_pages:
                break
            page += 1
        return collected

    def search_deliberations(
        self,
        query: str,
        *,
        site_id: int | None = None,
        per_page: int = 10,
        page: int = 1,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"q": query, "per_page": per_page, "page": page}
        if site_id is not None:
            params["site_id"] = site_id
        data = self._get_path("search", params=params)
        return data if isinstance(data, list) else []

    def list_subsite_posts(
        self,
        site_id: int,
        *,
        per_page: int = 50,
        page: int = 1,
    ) -> list[dict[str, Any]]:
        data = self._get_path(
            "subsite-posts",
            params={"site_id": site_id, "per_page": per_page, "page": page},
        )
        return data if isinstance(data, list) else []

    def search_archive_posts(
        self,
        query: str,
        *,
        per_page: int = 10,
        page: int = 1,
    ) -> list[dict[str, Any]]:
        """Search archived deliberations via WordPress REST on archive.opengov.gr."""
        data = self._get(
            f"{self.archive_wp_base_url}/posts",
            params={"search": query, "per_page": per_page, "page": page},
        )
        if not isinstance(data, list):
            return []

        normalized: list[dict[str, Any]] = []
        for raw in data:
            title_obj = raw.get("title") or {}
            title = strip_html(
                title_obj.get("rendered", "") if isinstance(title_obj, dict) else str(title_obj)
            )
            content_obj = raw.get("content") or {}
            content = (
                content_obj.get("rendered", "")
                if isinstance(content_obj, dict)
                else str(content_obj)
            )
            link_match = _ARCHIVE_DELIB_LINK_RE.search(content or "")
            archive_site_slug: str | None
            permalink: str | None
            if link_match:
                archive_site_slug = link_match.group(1)
                post_id = int(link_match.group(2))
                permalink = f"https://archive.opengov.gr/{archive_site_slug}/?p={post_id}"
            else:
                archive_site_slug = None
                try:
                    post_id = int(raw.get("id"))
                except (TypeError, ValueError):
                    continue
                permalink = str(raw.get("link") or "") or None

            normalized.append(
                {
                    "id": post_id,
                    "site_id": None,
                    "title": title,
                    "site_name": None,
                    "permalink": permalink,
                    "archive_site_slug": archive_site_slug,
                    "archive_home_post_id": raw.get("id"),
                    "source": "archive",
                }
            )
        return normalized
