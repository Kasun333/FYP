"""Regression checks against the collected, two-column Constitution reference PDF."""
import hashlib

import pytest

from lklegis.extractors.pdf_text import load_extraction
from lklegis.parsers.constitution_reference import reference_layouts
from lklegis.parsers.structure import Parser, _provisions, iter_sections
from lklegis.postgres.store import subprovisions
from lklegis.registry import load_instrument, load_file, raw_path


@pytest.fixture(scope="module")
def parsed():
    ext = load_extraction('F-34e9c8094201bf98')
    if ext is None:
        pytest.skip('Collected Constitution reference required')
    before = ext.model_dump_json()
    layouts = reference_layouts(ext)
    assert ext.model_dump_json() == before
    p = Parser(load_instrument('LK-CONST-1978'),layouts,'Article')
    first = p.parse()
    p.warnings = []
    result = p.parse(schedules_after=first['last_section_idx'])
    sections = list(iter_sections(_provisions(result['root'],'test','pymupdf_text_layer','Article',{})))
    return {s.label:s for s in sections},result,p.warnings,layouts


def test_reference_article_boundaries_recovered(parsed):
    sections,_,warnings,_ = parsed
    assert set(sections) == {str(n) for n in range(1,173)}-{'127'}
    assert len(warnings)==1 and 'printed 117' in warnings[0]
    for label in ['31','42','43','44','61','84','85','89','99','104','105','111','112']:
        assert sections[label].text.startswith(label)
    assert '61.' not in sections['60'].text
    assert '112.' not in sections['110'].text


def test_margin_headings_are_separate_from_body(parsed):
    s,_,_,layouts = parsed
    assert 'Acting' not in s['109'].text and 'appointments.' not in s['109'].text
    assert 'of the Parliament' not in s['42'].text
    assert 'their subjects' not in s['44'].text
    assert 'Official oath or' not in s['61'].text
    assert 'The election' not in s['31'].text.splitlines()[0]
    assert s['109'].heading.replace('\n',' ') == 'Acting appointments.'
    assert any(l.text=='Responsibility' for p in layouts for l in p.margin)
    assert not any('1/17' in s.text for s in s.values())


def test_undotted_article_and_subparagraph_are_preserved(parsed):
    s,_,_,_ = parsed
    assert s['31'].text.startswith('31 (1)')  # no invented punctuation
    assert ('1',) in subprovisions(s['31'].text)
    assert ('1','a') in subprovisions(s['31'].text)


def test_52_and_126_have_complete_separate_boundaries(parsed):
    s,_,_,_ = parsed
    assert set(('1','2','3','4')) <= {p[0] for p in subprovisions(s['52'].text)}
    assert '53.' not in s['52'].text
    assert s['126'].text.rstrip().endswith('reference.')
    assert 'final Court' not in s['126'].text


def test_source_misnumbering_is_preserved_for_review(parsed):
    s,result,_,_ = parsed
    unresolved = [e for e in result['editorial'] if e.get('reason')=='UNRESOLVED_ARTICLE_LABEL']
    assert unresolved[0]['text'].startswith('117. (1) The Supreme Court shall')
    assert all(e['printed_label']=='117' and e['expected_label']=='127' for e in unresolved)
    assert '127' not in s and '117' in s
    assert len(result['schedules'])==6


def test_original_pdf_integrity(parsed):
    f = load_file('F-34e9c8094201bf98')
    assert hashlib.sha256(raw_path(f).read_bytes()).hexdigest() == f.sha256
