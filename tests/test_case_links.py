"""Offline tests for linking facts across the whole case."""

from unittest import TestCase

from pipeline.graph_extraction.case_links import WINDOW, ask_links, fit_links, propose_case_links
from pipeline.graph_extraction.evaluate_links import score


def fact(identifier, speaker, start=0):
    quote = {"start_char": start, "end_char": start + 5, "evidence_text": f"quote {identifier}"}
    return {"fact_id": identifier, "source_type": speaker, "description": f"Fact {identifier}", "source": [quote]}


FACTS = [fact("F1", "NEUTRAL", 0), fact("F2", "NEUTRAL", 10), fact("F3", "PETITIONER_ALLEGATION", 20),
         fact("F4", "RESPONDENT_ARGUMENT", 30), fact("F5", "COURT_FINDING", 40), fact("F6", "COURT_FINDING", 50)]


def link(source, target, kind):
    return {"source": source, "target": target, "type": kind}


class CaseLinkTests(TestCase):
    def test_rules(self):
        for given, expected in (
            (link("F2", "F1", "PRECEDES"), ("F1", "F2")),
            (link("F5", "F3", "CONTRADICTED_BY"), ("F3", "F5")),
            (link("F4", "F3", "CONTRADICTED_BY"), ("F3", "F4")),
            (link("F6", "F5", "SUPPORTS"), ("F6", "F5")),
            (link("F5", "F6", "LEADS_TO"), ("F5", "F6")),
            (link("F5", "F6", "CONTRADICTED_BY"), None),
            (link("F5", "F3", "SUPPORTS"), None),
            (link("F1", "F5", "PRECEDES"), None),
            (link("F1", "F1", "SUPPORTS"), None),
        ):
            with self.subTest(given):
                kept = [(row["source"], row["target"]) for row in fit_links([given], FACTS)]
                self.assertEqual(kept, [expected] if expected else [])
        self.assertEqual(len(fit_links([link("F5", "F6", "SUPPORTS"), link("F6", "F5", "SUPPORTS")], FACTS)), 1)

    def test_every_fact_is_a_target_once_and_requests_stay_small(self):
        facts = [fact(f"F{i}", "NEUTRAL", i) for i in range(1, 151)]
        for size in (0, 4):
            sent = []

            def request(key, prompt, payload, schema, budget):
                sent.append(payload)
                return {"links": []}

            ask_links(request, "case_links", facts, size)
            self.assertEqual([t for payload in sent for t in payload["targets"]], [f["fact_id"] for f in facts])
            for payload in sent:
                shown = {row.split()[0] for row in payload["facts"]}
                self.assertLessEqual(len(shown), WINDOW)
                self.assertLessEqual(set(payload["targets"]), shown)

    def test_new_links_quote_both_facts_and_skip_linked_pairs(self):
        graph = {"facts": list(reversed(FACTS)), "fact_relationships": [{"source_fact_id": "F5", "target_fact_id": "F6"}]}
        replies = iter([{"links": [link("F3", "F4", "CONTRADICTED_BY")]}, {"links": [link("F5", "F6", "SUPPORTS")]}])
        rows = propose_case_links(lambda *_: next(replies), graph)
        self.assertEqual([(r["source_fact_id"], r["target_fact_id"], r["raw_relationship"]) for r in rows], [("F3", "F4", "OPPOSED_BY")])
        self.assertEqual([q["evidence_text"] for q in rows[0]["source"]], ["quote F4", "quote F3"])

    def test_score(self):
        known = [{"source_fact_id": "F3", "target_fact_id": "F5", "relationship_type": "CONTRADICTS"},
                 {"source_fact_id": "F5", "target_fact_id": "F6", "relationship_type": "SUPPORTS"}]
        counts = score([link("F3", "F5", "CONTRADICTED_BY"), link("F6", "F5", "SUPPORTS"), link("F1", "F2", "PRECEDES")], known)
        self.assertEqual((counts["proposed"], counts["known"], counts["found"], counts["right"]), (3, 2, 2, 1))
