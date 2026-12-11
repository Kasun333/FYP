"""Export FR claim/decision article candidates, incident evidence and PostgreSQL coverage.

Run from FYP: legislation/.venv/Scripts/python.exe pipeline/analysis/fr_case_articles.py
The database is read only. This is an auditable extraction, not a legal finding that
every cited provision was applied or that an automatically selected date governs.
"""
from __future__ import annotations

import argparse
import bisect
from collections import Counter, defaultdict
import csv
from datetime import date, datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT / 'legislation/src'))

PREFIX = re.compile(r'\b(?:Articles?|Arts?\.?|Artide)\s*',re.I)
NUMBER = re.compile(r'([0-9Il](?:[ \t]*[0-9Il]){0,2})(?:[ \t]*([A-Z]{1,3}))?(?!\w|[ \t]*\d)')
SUB = re.compile(r'[ \t]*\([ \t]*([0-9A-Za-z]{1,8})[ \t]*\.?[ \t]*\)')
JOIN = re.compile(r'[ \t]*(?:,[ \t]*(?:and[ \t]+)?|and[ \t]+|&[ \t]*)(?=[\dIl(])',re.I)
RANGE = re.compile(r'[ \t]*(?:to[ \t]+|[-–][ \t]*)(?=\d)',re.I)
FOREIGN = re.compile(r'Indian Constitution|Constitution of India|Constitution of (?:the )?(?:United States|USA|Pakistan|Bangladesh)|'
                     r'Universal Declaration|International Covenant|European Convention|ICCPR|UDHR',re.I)
CLAIM = re.compile(r'leave\s+to\s+proceed|(?:petitioner|applicant).{0,140}(?:complain|alleg|contend|claim|infring|violat|praye)|'
                   r'(?:his|her|their|petitioners?\W?s?)\s+fundamental\s+rights|APPLICATION\s+(?:under|for)',re.I)
FINDING = re.compile(r'\b(?:I|we)\s+(?:therefore\s+|accordingly\s+)?(?:hold|find|declare|conclude)|'
                     r'\b(?:I am|we are)\s+(?:of the (?:view|opinion)|satisfied)|'
                     r'Court\s+(?:grants?|dismiss(?:es|ed)|declares?|issued specific directions)',re.I)
BOUNDARY = re.compile(r'Cases?\s+(?:referred|cited)|Authorities\s+(?:referred|cited)',re.I)
MONTHS = {m.lower():i for i,m in enumerate(['January','February','March','April','May','June',
    'July','August','September','October','November','December'],1)}
for _month,_number in list(MONTHS.items()): MONTHS[_month[:3]]=_number
MONTH = r'(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Oct|Nov|Dec)'
DATE_PATTERNS = [
    ('DMY',re.compile(r'(?<![\d/])(\d{1,2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*((?:19|20)\d{2}|\d{2})(?!\d)')),
    ('OCR_DMY',re.compile(r'(?<!\d)(\d{1,2})\.(\d{1,2})((?:19|20)\d{2})(?!\d)')),
    ('D_MONTH_Y',re.compile(r'\b(\d{1,2})(?:st|nd|rd|th)?\s*('+MONTH+r')\.?\s*,?\s*((?:19|20)\d{2})\b',re.I)),
    ('MONTH_D_Y',re.compile(r'\b('+MONTH+r')\.?\s+(\d{1,2})(?:st|nd|rd|th)?\s*[, .]?\s*((?:19|20)\d{2})\b',re.I)),
]
EVENT = re.compile(r'arrest|detain|detention|assault|tortur|dismiss|terminat|interdict|refus|reject|cancel|'
                   r'impugned|challeng|evict|seiz|seized|demoli|abduct|shoot|shot|killed|denied|'
                   r'non.?selection|not appoint|suspend|suspension|prohibit|transfer',re.I)
PROCEDURAL = re.compile(r'(?:filed|lodged|made|instituted|presented)\s+(?:this |the |an? |his |her )?(?:application|petition)|'
                        r'leave to proceed|came up for|hearing|heard on|judgment|judgement|SC minutes|S\.C\. minutes',re.I)
OWN_CASE = re.compile(r'petitioner|applicant|respondent|impugned|challenged',re.I)
PRECEDENT = re.compile(r'\b[A-Z][\w.-]+\s+v\.?\s+[A-Z]|(?i:\bin that case\b|\bthat petitioner\b)')


def compact(text):
    return re.sub(r'\s+',' ',text).strip()


def paragraph(text, pos):
    start=text.rfind('\n',0,pos)+1
    end=text.find('\n',pos)
    return start,len(text) if end<0 else end


def excerpt(text, start, end, radius=260):
    a,b=paragraph(text,start)
    return compact(text[max(a,start-radius):min(b,end+radius)])


def page_at(record,pos):
    pages=record.get('pages',[])
    index=bisect.bisect_right([p['start'] for p in pages],pos)-1
    return pages[index] if index>=0 else {}


def article_mentions(text):
    """Explicit Article/Art citations, lists and inherited numeric paragraphs.

    Bare numbers elsewhere are never assumed to be constitutional references.
    """
    for prefix in PREFIX.finditer(text):
        pos=prefix.end(); previous=None; previous_sub=[]; limit=pos+200
        for _ in range(25):
            if pos>limit: break
            number=NUMBER.match(text,pos)
            inherited=False
            if number:
                raw_number=number[1]
                normalized_number=re.sub(r'\s+','',raw_number).replace('I','1').replace('l','1')
                article=normalized_number+(number[2] or '')
                if not 1<=int(article.rstrip('ABCDEFGHIJKLMNOPQRSTUVWXYZ'))<=172: break
                sub=[]; pos=number.end()
            elif previous and SUB.match(text,pos):
                article=previous;sub=[];inherited=True;raw_number=article
            else: break
            while (part:=SUB.match(text,pos)) and len(sub)<3:
                sub.append(part[1]);pos=part.end()
            if inherited and sub and sub[0].isalpha() and previous_sub and previous_sub[0].isdigit():
                sub=[previous_sub[0],*sub]
            normalization=[]
            if number and raw_number!=normalized_number:normalization.append('OCR_ARTICLE_NUMBER_NORMALIZED')
            if sub and sub[0] in ('I','l'):
                sub[0]='1';normalization.append('OCR_FIRST_PARAGRAPH_I_l_TO_1')
            if len(sub)>1:
                for i in range(1,len(sub)):
                    if sub[i].isupper():sub[i]=sub[i].lower();normalization.append('SUBPARAGRAPH_CASE_NORMALIZED')
            yield {'article':article,'sub':sub,'start':prefix.start(),'end':pos,
                'raw':text[prefix.start():pos],'normalization':' | '.join(normalization)}
            previous,previous_sub=article,sub
            join=JOIN.match(text,pos)
            range_join=RANGE.match(text,pos) if not sub else None
            if range_join:
                # Ranges are explicit; expand only plain whole-article numeric ranges.
                next_number=NUMBER.match(text,range_join.end())
                if next_number and article.isdigit() and not next_number[2] and not SUB.match(text,next_number.end()):
                    end=int(re.sub(r'\s+','',next_number[1]).replace('I','1').replace('l','1'))
                    if int(article)<end<=172:
                        for n in range(int(article)+1,end):
                            yield {'article':str(n),'sub':[],'start':prefix.start(),'end':next_number.end(),
                                'raw':text[prefix.start():next_number.end()],'normalization':'EXPANDED_EXPLICIT_RANGE'}
                        pos=range_join.end();continue
                break
            if join:
                pos=join.end()
            elif SUB.match(text,pos):
                # E.g. Articles 13(1)(2)(3) is a paragraph list, not nested numeric levels.
                pass
            else: break


def primary_articles(record):
    text=record['text']; match=BOUNDARY.search(text)
    head_end=min(match.start() if match else 3500,8000)
    held=re.search(r'\bHeld\b',text[:head_end],re.I)
    items=defaultdict(list); exclusions=Counter()
    for hit in article_mentions(text):
        # Consecutive numeric parentheses denote siblings; letters/roman labels remain nested.
        paths=[[s] for s in hit['sub']] if len(hit['sub'])>1 and all(s.isdigit() for s in hit['sub']) else [hit['sub']]
        context=excerpt(text,hit['start'],hit['end'])
        a,b=paragraph(text,hit['start']);para=text[a:b]
        if FOREIGN.search(para): exclusions['foreign_or_international_context']+=1;continue
        if hit['start']>=head_end:
            # A precedent's petitioner or quoted "I hold" is not this case's claim/decision.
            prior=text[max(head_end,a-1800):a]
            quoted=para.lstrip().startswith(('"','“','\ufffd'))
            prior_quote=PRECEDENT.search(prior) and re.search(r'(?:held|observed|stated|Justice[^\n]{0,80}|J\.)\s*:\s*\n',prior,re.I)
            if PRECEDENT.search(para) or (quoted and not re.search(r'\b(?:in this case|I therefore hold)\b',para,re.I)) or (FINDING.search(context) and prior_quote):
                exclusions['precedent_or_quoted_discussion']+=1;continue
        role=None
        if hit['start']<head_end:
            role='HEADNOTE_DECISION' if held and hit['start']>held.start() else 'HEADNOTE_CLAIM_OR_ISSUE'
        elif FINDING.search(context): role='COURT_DECISION_CANDIDATE'
        elif CLAIM.search(context): role='FR_CLAIM_CANDIDATE'
        if role is None: exclusions['discussion_only']+=1;continue
        page=page_at(record,hit['start'])
        for sub in paths:
            key=(hit['article'],tuple(sub))
            items[key].append({'role':role,'quote':context,'raw_citation':hit['raw'],
                'offset':hit['start'],'pdf_page':page.get('page'),'printed_page':page.get('printed_page'),
                'normalization':hit['normalization']})
    return items,dict(exclusions)


def dates_in(text):
    found=[]
    for kind,pattern in DATE_PATTERNS:
        for m in pattern.finditer(text):
            a,b,y=m.groups();flags=[]
            year=int(y)
            if len(y)==2:
                year+=2000 if year<=29 else 1900;flags.append('TWO_DIGIT_YEAR_EXPANDED')
            if kind=='MONTH_D_Y': month=MONTHS[a.lower()];day=int(b)
            elif kind=='D_MONTH_Y': day=int(a);month=MONTHS[b.lower()]
            else: day=int(a);month=int(b)
            try: value=date(year,month,day)
            except ValueError: continue
            if kind=='OCR_DMY': flags.append('MISSING_DATE_SEPARATOR_REPAIRED')
            if any(m.start()<f['end'] and f['start']<m.end() for f in found): continue
            found.append({'date':str(value),'year':year,'start':m.start(),'end':m.end(),'raw':m.group(),'flags':flags})
    return sorted(found,key=lambda x:x['start'])


def incident_metadata(record, override=None):
    text=record['text']; candidates=[];header=[]
    for item in dates_in(text):
        context=excerpt(text,item['start'],item['end'],180)
        if item['start']<450:
            header.append({**item,'evidence':context});continue
        # Require incident language close to the date and an actor in its paragraph.
        a,b=paragraph(text,item['start']); para=text[a:b]
        near=text[max(a,item['start']-130):min(b,item['end']+130)]
        if not EVENT.search(near) or not OWN_CASE.search(para): continue
        if PROCEDURAL.search(near): continue
        if re.search(r'\bv\.\s+[A-Z]|\b(?:Act|Ordinance)\s*,?\s*No\b',near) and not re.search(r'impugned|challenged|arrested|assaulted',near,re.I): continue
        page=page_at(record,item['start'])
        candidates.append({**item,'evidence':context,'pdf_page':page.get('page'),'printed_page':page.get('printed_page')})
    # Explicit year-only event descriptions; exclude Act/report/case-number years.
    for m in re.finditer(r'\b(?:in|during)\s+((?:19|20)\d{2})\b',text,re.I):
        if any(c['start']<=m.start()<c['end'] for c in candidates):continue
        a,b=paragraph(text,m.start());near=text[max(a,m.start()-100):min(b,m.end()+100)]
        if EVENT.search(near) and OWN_CASE.search(near) and not PROCEDURAL.search(near):
            candidates.append({'date':None,'year':int(m[1]),'start':m.start(),'end':m.end(),'raw':m.group(),
                'flags':['YEAR_ONLY'],'evidence':excerpt(text,m.start(),m.end(),180),'pdf_page':page_at(record,m.start()).get('page')})
    unique_dates=sorted({c['date'] for c in candidates if c['date']})
    years=sorted({c['year'] for c in candidates})
    result={'incident_date':unique_dates[0] if len(unique_dates)==1 and len(years)==1 else '',
        'incident_year':years[0] if len(years)==1 else '',
        'incident_date_status':'CANDIDATE_REQUIRES_REVIEW' if len(years)==1 else 'MULTIPLE_YEARS_REQUIRES_REVIEW' if years else 'NOT_IDENTIFIED',
        'incident_year_candidates':years,'incident_candidates':candidates,'header_dates_not_incident':header,
        'incident_evidence':' | '.join(dict.fromkeys(c['evidence'] for c in candidates))[:1800]}
    if override:
        value=date.fromisoformat(override['incident_date'])
        phrase=override['evidence_contains']
        if phrase not in text: raise ValueError(f"Override evidence changed: {record['case_id']}")
        result.update(incident_date=str(value),incident_year=value.year,incident_date_status='SOURCE_PASSAGE_CHECKED',
                      incident_evidence=override['reason']+' | '+phrase,override=override)
    return result


class Coverage:
    def __init__(self,conn):
        self.conn=conn
        conn.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        self.revision,self.checked=conn.execute('SELECT r.revision_id,r.coverage_checked_on FROM constitution.dataset_revision r '
            'JOIN constitution.active_dataset USING(revision_id)').fetchone()
        self.articles={r[0] for r in conn.execute('SELECT provision_key FROM constitution.provision WHERE revision_id=%s',(self.revision,))}
        self.subs={(key,tuple(path)) for key,path in conn.execute('SELECT DISTINCT v.provision_key,s.sub_path FROM constitution.subprovision_version s '
            'JOIN constitution.provision_version v USING(revision_id,version_id) WHERE s.revision_id=%s',(self.revision,))}
        self.subs.update((key,tuple(path)) for key,path in conn.execute('SELECT provision_key,sub_path FROM constitution.early_base_subprovision WHERE revision_id=%s',(self.revision,)))
        self.boundaries=defaultdict(set)
        for key,start,end in conn.execute('SELECT provision_key,valid_from,valid_until FROM constitution.provision_version WHERE revision_id=%s',(self.revision,)):
            self.boundaries[key].update(d for d in (start,end) if d is not None)
        self.early_dates={r[0] for r in conn.execute("SELECT certified_on FROM constitution.early_amendment_event WHERE revision_id=%s AND enactment_status='ENACTED' AND certified_on IS NOT NULL",(self.revision,))}
        self.early_dates.add(date(1978,9,7))
        self.cache={}

    def check(self,article,sub,incident):
        key='s'+article
        row={'db_article_present':'YES' if key in self.articles else 'NO',
             'db_subarticle_present_any_version':('YES' if (key,tuple(sub)) in self.subs else 'NO') if sub else 'NOT_REQUESTED',
             'date_check_basis':'NOT_CHECKED_NO_RESOLVED_INCIDENT_YEAR','strict_statuses':'','research_statuses':'',
             'strict_text_available_for_period':'NOT_CHECKED','research_text_available_for_period':'NOT_CHECKED',
             'strict_confidence':'NOT_CHECKED','research_confidence':'NOT_CHECKED','database_warnings':'',
             'database_revision':self.revision,'coverage_checked_on':str(self.checked)}
        if not incident['incident_year']: return row,[]
        year=int(incident['incident_year'])
        start=date.fromisoformat(incident['incident_date']) if incident['incident_date'] else date(year,1,1)
        end=start if incident['incident_date'] else date(year,12,31)
        days=sorted({start,end}|{d for d in self.boundaries[key]|self.early_dates if start<=d<=end})
        results=[]
        for day in days:
            cachekey=(article,tuple(sub),day)
            if cachekey not in self.cache:
                strict,research=self.conn.execute('SELECT constitution.article_at(%s,%s,%s,%s),constitution.article_research_at(%s,%s,%s,%s)',
                    (article,day,sub,self.revision,article,day,sub,self.revision)).fetchone()
                self.cache[cachekey]={'date':str(day),'strict_status':strict['status'],'research_status':research['status'],
                    'strict_has_text':bool(strict.get('text')),'research_has_text':bool(research.get('text')),
                    'version_id':strict.get('version_id'),'baseline':strict.get('baseline'),
                    'research_representation':research.get('text_representation'),'research_scope':research.get('text_scope'),
                    'summary_note':research.get('summary_note'),'strict_confidence':strict.get('confidence'),
                    'research_confidence':research.get('confidence'),'strict_verification_status':strict.get('verification_status'),
                    'caveats':strict.get('caveats',[]),'research_assumptions':research.get('assumptions',[]),
                    'research_applicability_established':research.get('applicability_established'),
                    'research_exact_article_wording':research.get('exact_article_wording')}
            results.append(self.cache[cachekey])
        def availability(name):
            return 'ALL_CHECKED_DATES' if all(r[name] for r in results) else 'SOME_CHECKED_DATES' if any(r[name] for r in results) else 'NONE'
        row.update(date_check_basis='INCIDENT_DATE' if incident['incident_date'] else 'FULL_INCIDENT_YEAR_BOUNDARIES',
            strict_statuses=' | '.join(sorted({r['strict_status'] for r in results})),
            research_statuses=' | '.join(sorted({r['research_status'] for r in results})),
            strict_confidence=' | '.join(sorted({r['strict_confidence'] or 'UNSPECIFIED' for r in results})),
            research_confidence=' | '.join(sorted({r['research_confidence'] or 'UNSPECIFIED' for r in results})),
            database_warnings=' | '.join(sorted({v for r in results for v in [*r['caveats'],*r['research_assumptions'],r['summary_note']] if v})),
            strict_text_available_for_period=availability('strict_has_text'),research_text_available_for_period=availability('research_has_text'))
        return row,results


def write_csv(path,rows):
    with path.open('w',encoding='utf-8-sig',newline='') as handle:
        writer=csv.DictWriter(handle,fieldnames=list(rows[0]))
        writer.writeheader();writer.writerows(rows)


def export(output):
    from lklegis.postgres.store import connect
    source=ROOT/'dataset/fundamental_rights'
    with (source/'manifest.csv').open(encoding='utf-8-sig',newline='') as stream:
        manifest={r['case_id']:r for r in csv.DictReader(stream)}
    records=[json.loads(line) for line in (source/'cases_clean.jsonl').read_text(encoding='utf-8').splitlines() if line.strip()]
    if len(records)!=len(manifest) or {r['case_id'] for r in records}!=set(manifest):raise ValueError('FR manifest/record mismatch')
    override_path=Path(__file__).with_name('fr_case_incident_overrides.csv')
    with override_path.open(encoding='utf-8-sig',newline='') as stream: overrides={r['case_id']:r for r in csv.DictReader(stream)}
    if set(overrides)-set(manifest):raise ValueError('Override references a case outside the FR selection')
    rows=[];cases=[];audit=[]
    with connect() as conn:
        coverage=Coverage(conn)
        for record in sorted(records,key=lambda r:r['case_id']):
            caseid=record['case_id'];m=manifest[caseid]
            incident=incident_metadata(record,overrides.get(caseid));articles,excluded=primary_articles(record)
            base={'case_id':caseid,'case_name':record['case_name'],'incident_year':incident['incident_year'],
                'incident_date':incident['incident_date'],'incident_date_status':incident['incident_date_status'],
                'report_year':m['year'],'incident_year_candidates':' | '.join(map(str,incident['incident_year_candidates']))}
            case_row={**base,'article_reference_count':len(articles),'articles':' | '.join(a+''.join('('+s+')' for s in sub) for a,sub in articles),
                'incident_evidence':incident['incident_evidence'],'case_text_file':m['source_clean_text_path']}
            cases.append(case_row)
            case_audit={'case_id':caseid,'incident':incident,'excluded_citation_counts':excluded,'articles':[]}
            for (article,sub),evidence in sorted(articles.items(),key=lambda kv:(int(re.match(r'\d+',kv[0][0])[0]),kv[0])):
                check,checks=coverage.check(article,list(sub),incident)
                citation=article+''.join('('+s+')' for s in sub)
                roles=sorted({e['role'] for e in evidence})
                selected=sorted(evidence,key=lambda e:('DECISION' not in e['role'],e['offset']))[:3]
                row={**base,'article':article,'sub_path':'.'.join(sub),'article_reference':citation,'provision_key':'s'+article,
                    'article_roles':' | '.join(roles),'application_verification':'CANDIDATE_REQUIRES_LEGAL_REVIEW',
                    'citation_normalization':' | '.join(sorted({e['normalization'] for e in evidence if e['normalization']})),
                    **check,'incident_evidence':incident['incident_evidence'],
                    'article_evidence':' | '.join(e['quote'] for e in selected),
                    'evidence_pdf_pages':' | '.join(map(str,sorted({e['pdf_page'] for e in evidence if e['pdf_page']}))),
                    'case_text_file':m['source_clean_text_path'],'case_pdf_file':'dataset/fundamental_rights/'+m['pdf_path']}
                rows.append(row)
                case_audit['articles'].append({'article':article,'sub':list(sub),'evidence':evidence,'database':check,'date_checks':checks})
            case_row.update(db_articles_present=sum(a['database']['db_article_present']=='YES' for a in case_audit['articles']),
                db_articles_missing=sum(a['database']['db_article_present']=='NO' for a in case_audit['articles']),
                db_subarticle_references_missing=' | '.join(a['article']+''.join('('+s+')' for s in a['sub']) for a in case_audit['articles'] if a['database']['db_subarticle_present_any_version']=='NO'),
                strict_statuses=' | '.join(sorted({s for a in case_audit['articles'] for s in a['database']['strict_statuses'].split(' | ') if s})),
                application_verification='CANDIDATE_REQUIRES_LEGAL_REVIEW' if articles else 'NO_PRIMARY_ARTICLES_IDENTIFIED')
            audit.append(case_audit)
    if not rows:raise ValueError('No claim/decision article candidates extracted')
    output.mkdir(parents=True,exist_ok=True)
    write_csv(output/'fr_case_articles.csv',rows)
    write_csv(output/'fr_case_incident_years.csv',cases)
    (output/'fr_case_article_evidence.jsonl').write_text('\n'.join(json.dumps(r,ensure_ascii=False) for r in audit)+'\n',encoding='utf-8')
    summary={'generated_at':datetime.now(timezone.utc).isoformat(),'cases':len(cases),'case_article_rows':len(rows),
        'cases_with_article_candidates':sum(c['article_reference_count']>0 for c in cases),
        'incident_date_status_counts':dict(Counter(c['incident_date_status'] for c in cases)),
        'article_presence_counts':dict(Counter(r['db_article_present'] for r in rows)),
        'subarticle_presence_counts':dict(Counter(r['db_subarticle_present_any_version'] for r in rows)),
        'strict_status_counts':dict(Counter(r['strict_statuses'] or 'DATE_NOT_RESOLVED' for r in rows)),
        'research_status_counts':dict(Counter(r['research_statuses'] or 'DATE_NOT_RESOLVED' for r in rows)),
        'database_revision':coverage.revision,'coverage_checked_on':str(coverage.checked),
        'input_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
            for p in [source/'cases_clean.jsonl',source/'manifest.csv',override_path,Path(__file__)]},
        'scope':'FR claim/decision candidates, including headnote primary issues; general discussion citations excluded.',
        'limitations':['Machine extraction is not a verified list of legally applied articles.',
            'Report years and header/hearing dates are not used as incident dates.',
            'Unresolved incident years are left blank; candidate years and passages are retained for review.',
            'Database presence does not establish date-specific applicability. Summary text is not verbatim legal wording.',
            'A whole-year check considers all stored article-version and early-certification boundaries; it is not an assumed January incident date.']}
    (output/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    return summary


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'dataset/fundamental_rights/article_coverage')
    args=parser.parse_args()
    print(json.dumps(export(args.output),indent=2))
