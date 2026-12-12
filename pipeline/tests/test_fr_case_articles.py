"""Extraction and temporal coverage regressions; no database writes or network."""
from collections import defaultdict
import csv
from datetime import date
import json
from pathlib import Path
import unittest

from pipeline.analysis.fr_case_articles import (
    Coverage, ROOT, article_mentions, dates_in, incident_metadata, primary_articles,
)


def record(text):
    return {'case_id':'test','text':text,'pages':[{'page':1,'printed_page':20,'start':0}]}


def refs(text):
    items,_=primary_articles(record(text))
    return {article+''.join('('+s+')' for s in sub) for article,sub in items}


class ArticleTests(unittest.TestCase):
    def test_spaced_ocr_numbers_preserve_subparagraphs(self):
        self.assertEqual(refs('Article 1 26(2), Article 1 2 (1), Art 154 A(3).'),
                         {'126(2)','12(1)','154A(3)'})
        self.assertTrue(next(article_mentions('Article 1 26'))['normalization'])

    def test_inherited_paragraphs_and_letters(self):
        self.assertEqual(refs('Articles 13(1), (2) and (3); Article 4(c) and (d); Article 14(1)(a) and (g).'),
                         {'13(1)','13(2)','13(3)','4(c)','4(d)','14(1)(a)','14(1)(g)'})

    def test_numeric_siblings_and_nested_paths(self):
        self.assertEqual(refs('Articles 13(1)(2)(3); Article 31(3A)(d)(i).'),
                         {'13(1)','13(2)','13(3)','31(3A)(d)(i)'})

    def test_dashes_and_numbered_findings_are_not_articles(self):
        self.assertEqual(refs('Directions issued under Article 126(4) -\n1. The Court ordered relief.'),{'126(4)'})
        self.assertEqual(refs('Articles 10 to 14 and Articles 15-17.'),{str(i) for i in range(10,18)})

    def test_ocr_subparagraphs_are_flagged(self):
        items=list(article_mentions('Article 14(l)(A)'))
        self.assertEqual(items[0]['sub'],['1','a'])
        self.assertIn('OCR_FIRST_PARAGRAPH',items[0]['normalization'])

    def test_foreign_precedent_and_general_discussion_excluded(self):
        text=('Fundamental Rights - Article 12(1).\nHeld: Article 126 permits relief.\nCases referred to:\n'
              'In Silva v. Perera the petitioner alleged a violation of Article 14.\n'
              'The petitioner alleged a violation of Article 19 of the Indian Constitution.\n'
              'Article 35 is discussed as background.\n'
              '"We hold that Article 11 was violated."\n')
        self.assertEqual(refs(text),{'12(1)','126'})

    def test_current_claim_and_decision_in_body(self):
        text=('Article 126.\nCases referred to:\nNone.\n'
              'The petitioner complains that Article 12(1) was infringed.\n'
              'We therefore hold that Article 11 was violated.\n')
        items,_=primary_articles(record(text))
        self.assertEqual(items[('11',())][0]['role'],'COURT_DECISION_CANDIDATE')
        self.assertIn(('12',('1',)),items)


class IncidentTests(unittest.TestCase):
    def test_header_and_application_date_not_used_as_incident(self):
        text=('SUPREME COURT\n12 January 2003\n'+'Header information. '*30+'\n'
              'The petitioner was arrested on 27 July 1992.\n'
              'The petitioner filed the application on 15 August 1993 alleging unlawful arrest.\n')
        result=incident_metadata(record(text))
        self.assertEqual(result['incident_year'],1992)
        self.assertEqual(result['incident_date'],'1992-07-27')
        self.assertEqual(result['incident_date_status'],'CANDIDATE_REQUIRES_REVIEW')
        self.assertTrue(result['header_dates_not_incident'])

    def test_multiple_incident_years_remain_unresolved(self):
        text=('Header. '*70+'\nThe petitioner was arrested on 1 January 1992.\n'
              'The petitioner was detained again on 2 January 1993.\n')
        result=incident_metadata(record(text))
        self.assertEqual(result['incident_year'],'')
        self.assertEqual(result['incident_year_candidates'],[1992,1993])

    def test_missing_separator_is_explicitly_flagged(self):
        result=dates_in('Direction dated 27.71992.')
        self.assertEqual(result[0]['date'],'1992-07-27')
        self.assertIn('MISSING_DATE_SEPARATOR_REPAIRED',result[0]['flags'])

    def test_reviewed_override_requires_matching_evidence(self):
        with self.assertRaisesRegex(ValueError,'Override evidence changed'):
            incident_metadata(record('Unrelated text'),{'incident_date':'1992-07-27','evidence_contains':'missing','reason':'review'})


class FakeConnection:
    def __init__(self):self.days=[]

    def execute(self,sql,args):
        day=args[1];self.days.append(day)
        available=date(2001,10,3)<=day<date(2001,11,1)
        result={'status':'IN_FORCE' if available else 'HISTORICAL_COVERAGE_GAP',
                'text':'stored text' if available else None,'confidence':'LOW'}
        class Cursor:
            def fetchone(self):return result,{**result,'status':'PROVISIONAL_REFERENCE_TEXT','text':'reference'}
        return Cursor()


class CoverageTests(unittest.TestCase):
    def coverage(self):
        c=Coverage.__new__(Coverage)
        c.conn=FakeConnection();c.revision='test';c.checked=date(2026,12,8)
        c.articles={'s12'};c.subs={('s12',('1',))};c.cache={}
        c.boundaries=defaultdict(set,{'s12':{date(2001,10,3),date(2001,11,1)}})
        c.early_dates={date(1978,9,7)}
        return c

    def test_whole_year_checks_start_end_and_each_boundary(self):
        c=self.coverage()
        row,checks=c.check('12',['1'],{'incident_year':2001,'incident_date':''})
        self.assertEqual(c.conn.days,[date(2001,1,1),date(2001,10,3),date(2001,11,1),date(2001,12,31)])
        self.assertEqual(row['strict_text_available_for_period'],'SOME_CHECKED_DATES')
        self.assertEqual(row['research_text_available_for_period'],'ALL_CHECKED_DATES')
        self.assertEqual(row['strict_statuses'],'HISTORICAL_COVERAGE_GAP | IN_FORCE')

    def test_unknown_incident_does_not_default_to_report_year(self):
        c=self.coverage()
        row,checks=c.check('12',['99'],{'incident_year':'','incident_date':'','report_year':2003})
        self.assertEqual(c.conn.days,[])
        self.assertEqual(row['db_article_present'],'YES')
        self.assertEqual(row['db_subarticle_present_any_version'],'NO')
        self.assertEqual(row['date_check_basis'],'NOT_CHECKED_NO_RESOLVED_INCIDENT_YEAR')

    def test_exact_date_is_not_expanded_to_whole_year(self):
        c=self.coverage()
        row,_=c.check('12',['1'],{'incident_year':2001,'incident_date':'2001-10-03'})
        self.assertEqual(c.conn.days,[date(2001,10,3)])
        self.assertEqual(row['date_check_basis'],'INCIDENT_DATE')


class DatasetRegressions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path=ROOT/'dataset/fundamental_rights/cases_clean.jsonl'
        cls.records={r['case_id']:r for r in map(json.loads,path.read_text(encoding='utf-8').splitlines())}

    def test_janapriya_incident_and_article(self):
        r=self.records['SLLR-2003-V1-030']
        with (ROOT/'pipeline/analysis/fr_case_incident_overrides.csv').open(encoding='utf-8') as f:
            override=next(csv.DictReader(f))
        incident=incident_metadata(r,override)
        self.assertEqual(incident['incident_date'],'1992-07-27')
        self.assertEqual(set(primary_articles(r)[0]),{('12',('1',))})

    def test_actual_ocr_and_foreign_precedent_regressions(self):
        items,_=primary_articles(self.records['SLLR-1983-V2-008'])
        self.assertNotIn(('1',()),items)
        self.assertIn(('13',('3',)),items)
        items,_=primary_articles(self.records['SLLR-1982-V2-047'])
        self.assertFalse(any(a=='19' for a,s in items))

    def test_fr_related_contempt_case_is_not_assigned_invented_articles(self):
        self.assertFalse(primary_articles(self.records['SLLR-1993-V1-027'])[0])

    def test_current_claim_after_precedent_list_is_retained(self):
        items,_=primary_articles(self.records['SLLR-1993-V2-023'])
        self.assertIn(('11',()),items)
        self.assertTrue(any(e['role']=='COURT_DECISION_CANDIDATE' for e in items[('11',())]))


if __name__=='__main__':unittest.main()
