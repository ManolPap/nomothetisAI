"""Tests for PDF header extraction used by OpenGov deliberation suggestions."""

import unittest

from app.features.field_23.services.opengov.header_extract import (
    build_search_queries,
    extract_header_meta_from_text,
    normalize_organization_label,
)
from app.features.field_23.services.opengov.suggest import (
    DeliberationCandidate,
    _merge_candidates,
    match_organization,
    similarity_score,
    suggest_deliberations_from_header,
)

SAMPLE_PAGE = """\
ΣΧΕΔΙΟ ΝΟΜΟΥ
ΥΠΟΥΡΓΕΙΟΥ ΕΡΓΑΣΙΑΣ ΚΑΙ ΚΟΙΝΩΝΙΚΗΣ ΑΣΦΑΛΙΣΗΣ
ΜΕ ΤΙΤΛΟ
«Ενσωμάτωση της Οδηγίας (ΕΕ) 2019/1152 του Ευρωπαϊκού Κοινοβουλίου και του
Συμβουλίου της 20ής Ιουνίου 2019 για διαφανείς και προβλέψιμους όρους εργασίας στην
Ευρωπαϊκή Ένωση. Απλοποίηση ψηφιακών διαδικασιών και ενίσχυση της Κάρτας
Εργασίας - Ρυθμίσεις για την αναβάθμιση της επιχειρησιακής λειτουργίας του
Υπουργείου Εργασίας και Κοινωνικής Ασφάλισης και της Επιθεώρησης Εργασίας.»
ΜΕΡΟΣ Α’
Σκοπός – Αντικείμενο
Άρθρο 1
Σκοπός
"""


class HeaderExtractTests(unittest.TestCase):
    def test_extracts_organization_and_quoted_title(self) -> None:
        meta = extract_header_meta_from_text(SAMPLE_PAGE)
        self.assertEqual(meta.organization_raw, "ΥΠΟΥΡΓΕΙΟΥ ΕΡΓΑΣΙΑΣ ΚΑΙ ΚΟΙΝΩΝΙΚΗΣ ΑΣΦΑΛΙΣΗΣ")
        assert meta.title_raw is not None
        self.assertTrue(meta.title_raw.startswith("Ενσωμάτωση της Οδηγίας"))
        self.assertIn("Κάρτας Εργασίας", meta.title_raw)

    def test_normalize_organization_genitive(self) -> None:
        self.assertEqual(
            normalize_organization_label("ΥΠΟΥΡΓΕΙΟΥ ΕΡΓΑΣΙΑΣ ΚΑΙ ΚΟΙΝΩΝΙΚΗΣ ΑΣΦΑΛΙΣΗΣ"),
            "ΥΠΟΥΡΓΕΙΟ ΕΡΓΑΣΙΑΣ ΚΑΙ ΚΟΙΝΩΝΙΚΗΣ ΑΣΦΑΛΙΣΗΣ",
        )

    def test_match_labor_ministry(self) -> None:
        matched = match_organization(
            "ΥΠΟΥΡΓΕΙΟΥ ΕΡΓΑΣΙΑΣ ΚΑΙ ΚΟΙΝΩΝΙΚΗΣ ΑΣΦΑΛΙΣΗΣ",
            [
                {
                    "site_id": 35,
                    "name": "ΥΠΟΥΡΓΕΙΟ ΕΡΓΑΣΙΑΣ ΚΑΙ ΚΟΙΝΩΝΙΚΗΣ ΑΣΦΑΛΙΣΗΣ",
                }
            ],
        )
        assert matched is not None
        self.assertEqual(matched.site_id, 35)
        self.assertGreaterEqual(matched.score, 0.99)

    def test_search_queries_are_short(self) -> None:
        meta = extract_header_meta_from_text(SAMPLE_PAGE)
        assert meta.title_raw is not None
        queries = build_search_queries(meta.title_raw)
        self.assertGreaterEqual(len(queries), 1)
        self.assertLessEqual(len(queries[0]), 140)
        self.assertNotIn("ΜΕΡΟΣ", queries[0])

    def test_similarity_prefers_close_titles(self) -> None:
        a = "Ενσωμάτωση της Οδηγίας (ΕΕ) 2019/1152 για διαφανείς όρους εργασίας"
        b = "Ενσωμάτωση της Οδηγίας (ΕΕ) 2019/1152 για διαφανείς και προβλέψιμους όρους εργασίας"
        c = "Νέα κίνητρα Άμεσων Ξένων Επενδύσεων"
        self.assertGreater(similarity_score(a, b), similarity_score(a, c))

    def test_archive_title_prefix_does_not_kill_match(self) -> None:
        pdf = (
            "Ενσωμάτωση της Οδηγίας (ΕΕ) 2019/1152 του Ευρωπαϊκού Κοινοβουλίου και του "
            "Συμβουλίου της 20ής Ιουνίου 2019 για διαφανείς και προβλέψιμους όρους εργασίας"
        )
        archive = (
            "Δημόσια ηλεκτρονική διαβούλευση για το σχέδιο νόμου με τίτλο: "
            "«Ενσωμάτωση της Οδηγίας (ΕΕ) 2019/1152 του Ευρωπαϊκού Κοινοβουλίου και του "
            "Συμβουλίου της 20ής Ιουνίου 2019 για διαφανείς και προβλέψιμους όρους εργασίας "
            "στην Ευρωπαϊκή Ένωση»"
        )
        self.assertGreaterEqual(similarity_score(pdf, archive), 0.55)

    def test_merge_collapses_same_post_across_sources(self):
        permalink = "https://opengov.gr/example/?p=123"
        search = DeliberationCandidate(
            post_id=123,
            site_id=35,
            title="Σχέδιο νόμου",
            site_name="Υπουργείο Εργασίας",
            permalink=permalink,
            score=0.81,
            source="search",
        )
        subsite = DeliberationCandidate(
            post_id=123,
            site_id=35,
            title="Σχέδιο νόμου",
            site_name="Υπουργείο Εργασίας",
            permalink=permalink,
            score=0.74,
            source="subsite",
        )
        archive = DeliberationCandidate(
            post_id=123,
            site_id=35,
            title="Σχέδιο νόμου",
            site_name="Υπουργείο Εργασίας",
            permalink=permalink,
            score=0.70,
            source="archive",
        )
        merged = _merge_candidates([search, subsite, archive])
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0].source, "search")
        self.assertEqual(merged[0].post_id, 123)


PDF_TITLE = "Ενσωμάτωση της Οδηγίας (ΕΕ) 2019/1152 για διαφανείς όρους εργασίας"


class _FakeOpenGovClient:
    def __init__(
        self,
        *,
        search_hits: list[dict] | None = None,
        archive_hits: list[dict] | None = None,
    ) -> None:
        self.search_hits = search_hits or []
        self.archive_hits = archive_hits or []
        self.archive_calls = 0

    def list_organizations(self) -> list[dict]:
        return [{"site_id": 35, "name": "ΥΠΟΥΡΓΕΙΟ ΕΡΓΑΣΙΑΣ ΚΑΙ ΚΟΙΝΩΝΙΚΗΣ ΑΣΦΑΛΙΣΗΣ"}]

    def search_deliberations(self, query: str, *, site_id=None, per_page: int = 10, page: int = 1):
        return self.search_hits

    def list_subsite_posts(self, site_id: int, *, per_page: int = 50, page: int = 1):
        return []

    def search_archive_posts(self, query: str, *, per_page: int = 10, page: int = 1):
        self.archive_calls += 1
        return self.archive_hits


class ArchiveFallbackTests(unittest.TestCase):
    def test_skips_archive_when_live_api_matches(self) -> None:
        client = _FakeOpenGovClient(
            search_hits=[
                {
                    "id": 10,
                    "site_id": 35,
                    "title": PDF_TITLE,
                    "site_name": "Υπουργείο Εργασίας",
                    "permalink": "https://www.opengov.gr/minlab/?p=10",
                }
            ],
            archive_hits=[
                {
                    "id": 99,
                    "site_id": None,
                    "title": PDF_TITLE,
                    "permalink": "https://archive.opengov.gr/minlab/?p=99",
                    "archive_site_slug": "minlab",
                }
            ],
        )
        result = suggest_deliberations_from_header(
            organization_raw="ΥΠΟΥΡΓΕΙΟΥ ΕΡΓΑΣΙΑΣ ΚΑΙ ΚΟΙΝΩΝΙΚΗΣ ΑΣΦΑΛΙΣΗΣ",
            title_raw=PDF_TITLE,
            client=client,  # type: ignore[arg-type]
        )
        self.assertEqual(client.archive_calls, 0)
        self.assertEqual(len(result["candidates"]), 1)
        self.assertEqual(result["candidates"][0]["source"], "search")
        self.assertEqual(result["candidates"][0]["post_id"], 10)

    def test_uses_archive_when_live_api_has_no_match(self) -> None:
        client = _FakeOpenGovClient(
            search_hits=[],
            archive_hits=[
                {
                    "id": 99,
                    "site_id": None,
                    "title": PDF_TITLE,
                    "permalink": "https://archive.opengov.gr/minlab/?p=99",
                    "archive_site_slug": "minlab",
                }
            ],
        )
        result = suggest_deliberations_from_header(
            organization_raw="ΥΠΟΥΡΓΕΙΟΥ ΕΡΓΑΣΙΑΣ ΚΑΙ ΚΟΙΝΩΝΙΚΗΣ ΑΣΦΑΛΙΣΗΣ",
            title_raw=PDF_TITLE,
            client=client,  # type: ignore[arg-type]
        )
        self.assertGreaterEqual(client.archive_calls, 1)
        self.assertEqual(len(result["candidates"]), 1)
        self.assertEqual(result["candidates"][0]["source"], "archive")
        self.assertEqual(result["candidates"][0]["post_id"], 99)


if __name__ == "__main__":
    unittest.main()
