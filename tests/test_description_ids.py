"""Offline tests for taking temporary IDs out of the fact descriptions."""

from unittest import TestCase

from pipeline.graph_extraction.description_ids import clean_chunks, clean_description

NAMES = {"E1": "Danny", "E2": "Leela Perera", "E4": "Constitution"}


class DescriptionIdTests(TestCase):
    def test_ids_become_names(self):
        for text, expected in {
            "The petitioner (E1) complained.": "The petitioner complained.",
            "Danny and Leela Perera (E1, E2) were arrested.": "Danny and Leela Perera were arrested.",
            "Both (E1 and E2), and others [E4].": "Both, and others.",
            "E1 and E2 were arrested.": "Danny and Leela Perera were arrested.",
            "Arrest of E1 violated E1's rights.": "Arrest of Danny violated Danny's rights.",
            "Danny E1 met E2 Leela Perera.": "Danny met Leela Perera.",
            "The petitioner (Danny, E1) met E2 (Leela Perera).": "The petitioner (Danny) met Leela Perera.",
            "E2 (the companion) left.": "Leela Perera (the companion) left.",
            "Article 13(1) of the Constitution, lot 10 and P2.": "Article 13(1) of the Constitution, lot 10 and P2.",
            "File E1/2020 and SE1 stay.": "File E1/2020 and SE1 stay.",
        }.items():
            with self.subTest(text):
                self.assertEqual(clean_description(text, NAMES, "The judgment."), (expected, []))

    def test_exhibits_and_unknown_ids_are_kept_and_listed(self):
        self.assertEqual(clean_description("The letter (E1) was sent to E2.", NAMES, "The letter marked E1 was sent."),
                         ("The letter (E1) was sent to Leela Perera.", ["E1"]))
        self.assertEqual(clean_description("E9 replied.", NAMES, ""), ("E9 replied.", ["E9"]))

    def test_model_numbers_are_used_when_the_chunk_was_renumbered(self):
        quote = [{"evidence_text": "E1 is a quote"}]
        fact = {"fact_id": "F1", "description": "E3 left.", "attribution": None, "source": quote,
                "predicate": {"raw_predicate": "left", "predicate_description": "E3 left"},
                "participants": [{"entity_id": "E2", "role_description": "Friend of E1", "source": quote}]}
        chunk = {"chunk_id": "c1", "fact_relationships": [], "facts": [fact, {**fact, "fact_id": "F2", "description": "E2 left."}],
                 "entities": [{"entity_id": "E1", "name": "Danny", "description": "", "aliases": ["E1", "Dan"]},
                              {"entity_id": "E2", "name": "Leela", "description": "", "aliases": []}]}
        review = {"temporary_ids": {"entities": {"E1": "E1", "E3": "E2"}}, "added_fact_ids": ["F2"]}
        (cleaned,), changed, _ = clean_chunks([chunk], [review], {"c1": ""})
        first, added = cleaned["facts"]
        self.assertEqual((first["description"], added["description"]), ("Leela left.", "Leela left."))
        self.assertEqual(first["predicate"]["predicate_description"], "Leela left")
        self.assertEqual(first["participants"][0], {"entity_id": "E2", "role_description": "Friend of Danny", "source": quote})
        self.assertEqual((changed, cleaned["entities"][0]["aliases"], fact["description"]), (2, ["Dan"], "E3 left."))
