"""Tests for OpenGov comment normalization."""

import unittest

from app.features.field_23.services.opengov.normalize_comments import (
    extract_article_number,
    extract_article_numbers,
    normalize_opengov_comment,
    normalize_opengov_comments,
)


class NormalizeOpenGovCommentsTests(unittest.TestCase):
    def test_extract_skips_unscoped_headings(self) -> None:
        self.assertEqual(extract_article_number("Γενικά σχόλια"), "")

    def test_extract_singular_article(self) -> None:
        self.assertEqual(
            extract_article_number("Άρθρο 21 – Ανάρτηση βασικών όρων εργασίας"),
            "21",
        )

    def test_extract_articles_range(self) -> None:
        self.assertEqual(
            extract_article_numbers(
                "ΜΕΡΟΣ Α΄ ΡΥΘΜΙΣΕΙΣ ΓΙΑ ΤΗΝ ΕΥΔΑΠ (Άρθρα 1-40)"
            ),
            [str(n) for n in range(1, 41)],
        )

    def test_normalize_comment_maps_fields(self) -> None:
        comments = normalize_opengov_comment(
            {
                "id": "23834",
                "article_title": "Άρθρο 3 Σκοπός",
                "author": "Μαίρη Καγιαννη",
                "content": "<p>Το νερό είναι δημόσιο αγαθό.</p>",
            }
        )
        self.assertEqual(len(comments), 1)
        comment = comments[0]
        self.assertEqual(comment.id, "23834")
        self.assertEqual(comment.target_article_number, "3")
        self.assertEqual(comment.participant, "Μαίρη Καγιαννη")
        self.assertEqual(comment.text, "Το νερό είναι δημόσιο αγαθό.")

    def test_normalize_range_expands_per_article(self) -> None:
        comments = normalize_opengov_comment(
            {
                "id": "99",
                "article_title": "ΜΕΡΟΣ Γ΄ (Άρθρα 60-61)",
                "author": "Α",
                "content": "<p>σχόλιο</p>",
            }
        )
        self.assertEqual([c.target_article_number for c in comments], ["60", "61"])
        self.assertEqual({c.id for c in comments}, {"99"})

    def test_normalize_skips_empty_content(self) -> None:
        self.assertEqual(
            normalize_opengov_comment(
                {"id": "1", "content": "<p></p>", "article_title": "Άρθρο 1"}
            ),
            [],
        )

    def test_normalize_batch_dedupes_by_id_and_article(self) -> None:
        comments = normalize_opengov_comments(
            [
                {
                    "id": "1",
                    "article_title": "Άρθρο 2",
                    "author": "Α",
                    "content": "<p>ένα</p>",
                },
                {
                    "id": "1",
                    "article_title": "Άρθρο 2",
                    "author": "Α",
                    "content": "<p>δύο</p>",
                },
            ]
        )
        self.assertEqual(len(comments), 1)
        self.assertEqual(comments[0].text, "δύο")


if __name__ == "__main__":
    unittest.main()
