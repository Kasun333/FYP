"""Offline tests for cited case IDs."""

from unittest import TestCase
from unittest.mock import Mock, patch

from knowledge_graph import ingestion
from pipeline.graph_extraction import citation_ids

OWNERS = {"SriLR:1978:1:128": {("SLLR-1978-V1-014", "Perera v. University Grants Commission")}}
REVIEWED = {"SLLR-A": [{"case_name": "Silva v. Fernando", "citation": "(1974) 78 NLR 123", "cited_case_id": ""}]}


class CitationIdTests(TestCase):
    def test_report_references(self):
        for text, expected in {
            "Ahuja's case AIR 1952 (SC) 235": "AIR-1952-SC-235",
            "Dorairajan v. Madras A.I.R. 1951 Supreme Court 226": "AIR-1951-SC-226",
            "Budhan v. Bihar A\\R 1955 (SC) 191": "AIR-1955-SC-191",
            "1954 AIR Madras page 1100": "AIR-1954-MADRAS-1100",
            "Venkata Ramiah v. State AIR 1964 Andh. Pr. 416": "AIR-1964-AP-416",
            "Vaid v. The State A.I.R. 1975 Himachal Pradesh 10": "AIR-1975-HP-10",
            "Riverina Transport v. Victoria (1936-37) 57 CLR 327": "CLR-57-327",
            "Fernando v. Jayaratna (1974) 78 NLR 123": "NLR-78-123",
            "Snowden v. Hughes (1944) 321 US 1, 88 L. ed. 497": "US-321-1",
            "Barbier v. Connolly 1885 US 28 LE 923": "LED-28-923",
            "29 L.Ed. 2nd 248": "LED2D-29-248",
            "R v. H.K. (1967) 1 All ER 226, 231": "ALLER-1967-1-226",
            "Jang Bahadur v. Principal (1951) A.I.R. Pep 59": "AIR-1951-PEPSU-59",
            "Gopalan v. Madras A.I.R. (37) 1950 S.C. 27": "AIR-1950-SC-27",
            "S.C. Application No. 12/79": None,
            "Brown v. Board of Education (1954)": None,
        }.items():
            with self.subTest(text):
                self.assertEqual(citation_ids.report_id(text), expected)

    def test_own_cases_and_checks(self):
        with patch.object(citation_ids, "catalogue", return_value=(OWNERS, {"SLLR-A": REVIEWED["SLLR-A"], "SLLR-1978-V1-014": []})):
            own = "Perera v. University Grants Commission (1978-79-80) 1 Sri L. R. page 128"
            self.assertEqual(citation_ids.identify("SLLR-A", own), ("SLLR-1978-V1-014", ""))
            self.assertIsNone(citation_ids.identify("SLLR-1978-V1-014", own + " ")[0])
            self.assertIsNone(citation_ids.identify("SLLR-A", "Dias v. Mendis (1978) 1 Sri L.R. 128")[0])
            self.assertEqual(citation_ids.identify("SLLR-A", "Silva v. Fernando")[0], "NLR-78-123")
            rows, checks = citation_ids.add_ids("SLLR-A", [{"cited_case_title": "Weber v. Kaiser"}])
            self.assertEqual((rows[0]["cited_case_id"], len(checks)), (None, 1))

    def test_court_case_numbers(self):
        for text, expected in {
            "S.C. 57/80": {(57, 1980)},
            "S.C. NO. 12 of 1979": {(12, 1979)},
            "S.C. NOS, 63 AND 68 OF 1980": {(63, 1980), (68, 1980)},
            "SC FR 351-353/2018": {(351, 2018), (352, 2018), (353, 2018)},
            "SC minutes 15/08/2012": set(),
        }.items():
            with self.subTest(text):
                self.assertEqual(citation_ids.docket_keys(text), expected)
        with (patch.object(citation_ids, "dockets", return_value={(57, 1980): {"SLLR-X"}}),
              patch.object(citation_ids, "opening_words", return_value=frozenset({"perera", "university"}))):
            find = citation_ids.docket_id
            self.assertEqual(find("Perera v. U.G.C., S.C. 57/80", "Perera v. U.G.C."), ("SLLR-X", ""))
            self.assertIsNone(find("Perera v. U.G.C., S.C. 57/80", "Perera v. U.G.C.", "SLLR-X")[0])
            with patch.object(citation_ids, "catalogue", return_value=({}, {"SLLR-A": []})):
                self.assertEqual(citation_ids.identify("SLLR-A", "Perera v. U.G.C., S.C. 57/80"), ("SLLR-X", ""))
            self.assertIn("name does not", find("Mendis v. Dias, S.C. 57/80", "Mendis v. Dias")[1])
            self.assertIsNone(find("Perera v. U.G.C., S.C. Appeal 57/80", "Perera v. U.G.C.")[0])

    def test_confirmed_citations_come_first(self):
        row = {"source_case_id": "SLLR-A", "case_name": "Bank of England v. Cutler", "cited_case_id": "KB-1908-2-208"}
        title = "Bank of England v. Cutler [1903] 2 K.B. 208"
        with (patch.object(citation_ids, "confirmed", return_value=[row]),
              patch.object(citation_ids, "catalogue", return_value=({}, {"SLLR-A": [], "SLLR-B": []}))):
            self.assertEqual(citation_ids.identify("SLLR-A", title), ("KB-1908-2-208", ""))
            self.assertEqual(citation_ids.identify("SLLR-B", title)[0], "KB-1903-2-208")
            row["source_case_id"] = "ANY"
            self.assertEqual(citation_ids.identify("SLLR-B", title)[0], "KB-1908-2-208")

    def test_same_name_with_another_application_number(self):
        reference = "S.C. Application No. 134/1982"
        self.assertTrue(citation_ids.same_docket("Fernando v. Liyanage, S.C. Application No. 134 of 1982", reference))
        self.assertTrue(citation_ids.same_docket("Fernando v. Liyanage", reference))
        self.assertTrue(citation_ids.same_docket("Siriwardena v. Liyanage, No. 120/80", "S.C. Application No. 120/82"))
        self.assertFalse(citation_ids.same_docket("Fernando v. Liyanage, S.C. Application No. 116/82", reference))
        self.assertFalse(citation_ids.same_docket("Maharaj v. A.G. (No. 2) [1979] AC 385", "(No. 1) [1977] 1 All ER 411"))

    def test_chunk_citations_get_ids_and_are_listed_once(self):
        def row(title, reference, treatment, quote):
            return {"cited_case_title": title, "citation_reference": reference, "citation_treatment": treatment,
                    "source": [{"evidence_text": quote}], "cited_case_id": None, "evidence_text": quote}
        text = "Fernando v. Jayaratna (1974) 78 NLR 123. Dias v. Mendis AIR 1955 (SC) 191."
        citations = [
            row("Fernando v. Jayaratna", "(1974) 78 NLR 123", "REFERRED_TO", "full"),
            row("Fernando v. Jayaratna", "E6", "FOLLOWED", "we follow Fernando"),
            row("Dias v. Mendis", "AIR 1955 (SC) 999", "REFERRED_TO", "Dias"),
            row("Weber v. Kaiser", None, "REFERRED_TO", "Weber"),
        ]
        with (patch.object(citation_ids, "confirmed", return_value=[]),
              patch.object(citation_ids, "catalogue", return_value=({}, {"SLLR-A": []}))):
            rows, checks = citation_ids.add_ids_to_chunks("SLLR-A", text, citations)
        self.assertEqual([r["cited_case_id"] for r in rows], ["NLR-78-123", None, None])
        self.assertEqual(rows[0]["cited_case_title"], "Fernando v. Jayaratna (1974) 78 NLR 123")
        self.assertEqual((rows[0]["citation_treatment"], rows[0]["evidence_text"]), ("FOLLOWED", "we follow Fernando"))
        self.assertEqual([q["evidence_text"] for q in rows[0]["source"]], ["we follow Fernando", "full"])
        self.assertEqual(len(checks), 2)
        self.assertIn("999 is not printed", checks[0])
        self.assertEqual(citations[0]["source"], [{"evidence_text": "full"}], "The input must not change")

    def test_labels_and_record_ids_are_not_references(self):
        for reference in ("REFERRED_TO", "DEPARTED_FROM", "REFERRED_TO.", "E6", "F9, F10", "F1, F3, F6"):
            with self.subTest(reference):
                row = {"cited_case_title": "Silva v. Fernando", "citation_reference": reference}
                self.assertEqual(citation_ids.full_title(row), "Silva v. Fernando")
        for reference in ("(1974) 78 NLR 123", "S.C. 121/82", "379"):
            with self.subTest(reference):
                row = {"cited_case_title": "Silva v. Fernando", "citation_reference": reference}
                self.assertEqual(citation_ids.full_title(row), f"Silva v. Fernando {reference}")

    def test_printed_line_replaces_a_short_quote_but_not_a_treatment(self):
        def rows(treatment):
            model = {"cited_case_title": "Fernando v. Jayaratna", "citation_reference": None, "citation_treatment": treatment,
                     "source": [{"evidence_text": "Fernando v."}], "cited_case_id": None, "evidence_text": "Fernando v."}
            line = "Fernando v. Jayaratna (1974) 78 NLR 123"
            printed = {**model, "cited_case_title": line, "citation_treatment": "REFERRED_TO",
                       "source": [{"evidence_text": line}], "evidence_text": line, "printed": True}
            with (patch.object(citation_ids, "confirmed", return_value=[]),
                  patch.object(citation_ids, "catalogue", return_value=({}, {"SLLR-A": []}))):
                return citation_ids.add_ids_to_chunks("SLLR-A", line, [model, printed])[0]
        (plain,), (followed,) = rows("REFERRED_TO"), rows("FOLLOWED")
        self.assertEqual((plain["cited_case_id"], plain["evidence_text"]), ("NLR-78-123", "Fernando v. Jayaratna (1974) 78 NLR 123"))
        self.assertEqual((followed["citation_treatment"], followed["evidence_text"]), ("FOLLOWED", "Fernando v."))
        self.assertNotIn("printed", plain)

    def test_import_keeps_the_cited_name(self):
        vocabulary = {"fact_relationship_types": ["SUPPORTS"], "citation_treatments": ["FOLLOWED"]}
        source = {"case_id": "SLLR-A", "case_title": "A v. B", "case_metadata": {}, "fact_relationships": [], "citations": [
            {"cited_case_id": "AIR-1952-SC-235", "cited_case_title": "Ahuja's case AIR 1952 (SC) 235",
             "citation_treatment": "FOLLOWED", "evidence_text": "Ahuja's case"}]}
        payload = ingestion.prepare_rows({"case_id": "SLLR-A", "facts": [], "entities": []}, source, vocabulary)
        tx = Mock()
        ingestion.run_ingestion(tx, payload)
        query, rows = tx.run.call_args.args[0], tx.run.call_args.kwargs["rows"]
        self.assertEqual(rows[0]["properties"]["cited_case_title"], "Ahuja's case AIR 1952 (SC) 235")
        self.assertIn("coalesce(target.case_title, row.properties.cited_case_title)", query)
