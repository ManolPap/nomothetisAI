"""Aggregate unique comment counts per target article number."""

from __future__ import annotations

from collections import defaultdict

from app.features.field_23.schemas import CommentCountsResponse, DeliberationRef
from app.features.field_23.services.comments.loader import load_legislative_comments


def build_comment_counts(deliberation: DeliberationRef) -> CommentCountsResponse:
    comments = load_legislative_comments(
        post_id=deliberation.post_id,
        site_id=deliberation.site_id,
        archive_site_slug=deliberation.archive_site_slug,
    )
    ids_by_article: dict[str, set[str]] = defaultdict(set)
    all_ids: set[str] = set()
    for comment in comments:
        article = comment.target_article_number.strip()
        if not article:
            continue
        ids_by_article[article].add(comment.id)
        all_ids.add(comment.id)

    counts_by_article = {
        article: len(ids)
        for article, ids in sorted(ids_by_article.items(), key=lambda item: item[0])
    }
    return CommentCountsResponse(
        counts_by_article=counts_by_article,
        comments_total=len(all_ids),
        articles_with_comments=len(counts_by_article),
    )
