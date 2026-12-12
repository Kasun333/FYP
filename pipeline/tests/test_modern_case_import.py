"""Regression checks for standalone judgments and FR docket classification."""
import sys
import unittest
from pathlib import Path
from collections import Counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from analysis.fr_cases import classify
from step3_clean_text import clean_case, strip_page_furniture


def record(header):
    return dict(case_id="SLLR-2025-X-test", case_name="test", court_guess="Supreme Court",
                layout="court_judgment", text=header, classification_header=header)


class ModernClassificationTests(unittest.TestCase):
    def test_modern_docket_variants(self):
        for docket in ["SC/FR/59/2025", "SC. FR. 46B/2014", "SC/FRA/59/2025",
                       "SC/FR APPLICATION 181/2016", "S.C. (F.R.) Application No. 21/2019",
                       "S.C. F/R No: 32/14", "SC. FR. Case No. REF 219/15", "S.C.[FR] No.337/2015",
                       "SC Application No. 459/2017 (FR)", "SC (FR) Applica\u019fon No: 123/2009",
                       "S.C. (F.R) Application. No. 191/17"]:
            with self.subTest(docket=docket):
                self.assertEqual(classify(record(docket))["tier"], "1 fr_case_number")

    def test_long_party_description_before_number(self):
        header = "In the matter of " + "a long description " * 20 + "\nSC/FR/59/2025"
        self.assertEqual(classify(record(header))["tier"], "1 fr_case_number")

    def test_application_under_articles_17_and_126(self):
        header = "In the matter of an application under and in terms of Articles 17 and 126 of the Constitution."
        self.assertEqual(classify(record(header))["tier"], "2 article_126")

    def test_appeal_citing_fr_case_is_not_fr(self):
        header = "SC/APPEAL/12/2024\nBEFORE: Justice Example\nSC/FR/59/2025\nfundamental rights"
        self.assertIsNone(classify(record(header)))

    def test_appeal_with_fr_wording_is_review_only(self):
        result = classify(record("SC/APPEAL/12/2024\nfundamental rights\nSC/FR/59/2025"))
        self.assertEqual(result["tier"], "not_fr_mention")

    def test_judgment_running_header_does_not_hide_number(self):
        self.assertEqual(classify(record("JUDGMENT\nPage 1 of 31\nSC/FR/59/2025"))["tier"], "1 fr_case_number")

    def test_mislabelled_running_header_with_explicit_fr_application(self):
        text = "SC Appeal 63/2018\nIn the matter of an Application under Articles 17 and 126 of the Constitution.\nS.C. (F/R) 63/2018"
        self.assertEqual(classify(record(text))["tier"], "1 fr_case_number")

    def test_special_number_with_explicit_article_126_application(self):
        text = "In the matter of an application under in terms of Article 126 of the Constitution.\nSC/Spl. 19/2007"
        self.assertEqual(classify(record(text))["tier"], "2 article_126")


class CleaningTests(unittest.TestCase):
    def test_number_above_page_number_survives(self):
        lines = ["SC. FR. 46B/2014", "1", "IN THE SUPREME COURT", "Article 12(1)"]
        body, removed = strip_page_furniture(lines, 1, "court_judgment")
        self.assertIn(lines[0], body)
        self.assertNotIn("1", body)
        self.assertEqual(removed, 1)

    def test_full_document_and_non_latin_text_preserved(self):
        class NoRepair:
            def fix_line(self, value):
                return value, 0
        pages = [dict(page=1, printed_page_inferred=1, text="SC/FR/5/2024\nසිංහල\nArticle 12(1)"),
                 dict(page=2, printed_page_inferred=2, text="The application is allowed.")]
        result, _ = clean_case("example", "example", pages, "court_judgment", NoRepair(), Counter())
        self.assertIn("සිංහල", result["text"])
        self.assertIn("application is allowed", result["text"])
        self.assertEqual(result["boundary"]["chars_cut_after"], 0)
        self.assertEqual(result["boundary"]["end_page"], 2)


if __name__ == "__main__":
    unittest.main()
