"""Reference inventory regressions: these do not test legal applicability."""
import json
import unittest

from pipeline.analysis.fr_other_laws import ROOT, extract


def record(text):
    return {'text':text,'pages':[{'page':1,'printed_page':20,'start':0}]}


class OtherLawsTests(unittest.TestCase):
    def test_constitution_is_not_an_instrument_match(self):
        hits,review=extract(record('Article 12(1) of the Constitution. Constitutional Amendment Act.'))
        self.assertFalse(hits)
        self.assertFalse(review)

    def test_full_title_wins_over_contained_short_title(self):
        hits,_=extract(record('Code of Criminal Procedure Act, No. 15 of 1979.'))
        self.assertEqual(len(hits),1)
        self.assertEqual(hits[0]['law_group'],'Code of Criminal Procedure Act')
        self.assertIn('15 of 1979',hits[0]['raw_reference'])

    def test_old_code_and_new_act_are_not_merged(self):
        hits,_=extract(record('Criminal Procedure Code and Code of Criminal Procedure Act.'))
        self.assertEqual({h['law_group'] for h in hits},{'Criminal Procedure Code','Code of Criminal Procedure Act'})

    def test_title_variants_and_regulation_family(self):
        hits,_=extract(record('Establishment Code; Establishments Code; Emergency (Miscellaneous Provisions and Powers) Regulations No. 1 of 1993.'))
        self.assertEqual([h['law_group'] for h in hits],['Establishments Code','Establishments Code','Emergency Regulations'])
        self.assertIn('1 of 1993',hits[-1]['raw_reference'])

    def test_foreign_and_precedent_context_stay_visible(self):
        hits,_=extract(record('In Silva v. Perera the Indian Penal Code was discussed.'))
        self.assertEqual(hits[0]['foreign_context'],'REVIEW_FOREIGN_CONTEXT')
        self.assertEqual(hits[0]['precedent_context'],'POSSIBLE_CITED_CASE_DISCUSSION')

    def test_unknown_instrument_and_numbered_circular_retained_for_review(self):
        hits,review=extract(record('Novel Licensing Act, No. 5 of 1985. Circular No. 19/2001.'))
        self.assertFalse(hits)
        self.assertEqual(len(review),2)
        self.assertEqual(review[1]['review_reason'],'NUMBER_ONLY_IDENTITY_UNRESOLVED')

    def test_publisher_and_doctrines_not_mislabelled_as_statutes(self):
        hits,review=extract(record('Sri Lanka Law Reports. Faculty of Law. English Common Law. Administrative Law.'))
        self.assertFalse(hits)
        self.assertFalse(review)

    def test_janapriya_instruments_and_source_offsets(self):
        path=ROOT/'dataset/fundamental_rights/cases_clean.jsonl'
        r=next(r for r in map(json.loads,path.read_text(encoding='utf-8').splitlines()) if r['case_id']=='SLLR-2003-V1-030')
        hits,review=extract(r)
        names={h['law_group'] for h in hits}
        self.assertIn('SJGH Board Act',names)
        self.assertIn('Establishments Code',names)
        self.assertIn('Circular No. 1389 (identify issuer from context)',names)
        self.assertTrue(any('662/11' in h['candidate_reference'] for h in review))
        for h in hits:
            self.assertEqual(r['text'][h['offset_start']:h['offset_end']],h['raw_reference'])
            self.assertEqual(h['printed_page'],h['pdf_page']+242)


if __name__=='__main__':unittest.main()
