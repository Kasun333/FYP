"""Inventory non-Constitution instruments mentioned in the existing FR case texts.

This is title detection, not a finding of applicability. Title groups can contain
multiple enactments/editions; original wording, context and page offsets are kept.
Unrecognized title-shaped references go to a separate review file.
"""
from __future__ import annotations

import argparse
import bisect
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]

# These aliases are observed title forms, not claims about current legal validity.
# Keep the older Criminal Procedure Code distinct from the named 1979 Code Act.
SPECS = [
    ('Code of Criminal Procedure Act', 'ACT', r'Code of Criminal Procedure Act'),
    ('Criminal Procedure Code', 'CODE', r'Criminal Procedure Code'),
    ('Criminal Procedure Act (short title unresolved)', 'ACT', r'Criminal Procedure Act'),
    ('Penal Code', 'CODE', r'Penal Code'),
    ('Civil Procedure Code', 'CODE', r'Civil Procedure Code'),
    ('Public Security Ordinance', 'ORDINANCE', r'Public Security Ordinance'),
    ('Police Ordinance', 'ORDINANCE', r'Police Ordinance'),
    ('Evidence Ordinance', 'ORDINANCE', r'Evidence Ordinance'),
    ('Prisons Ordinance', 'ORDINANCE', r'Prisons? Ordinance'),
    ('Courts Ordinance', 'ORDINANCE', r'Courts Ordinance'),
    ('Interpretation Ordinance', 'ORDINANCE', r'Interpretation Ordinance'),
    ('Interpretation (Amendment) Act', 'AMENDMENT_ACT', r'Interpretation \(Amendment\) Act'),
    ('Prevention of Terrorism Act', 'ACT', r'Prevention of Terrorism(?: \(Temporary Provisions\))? Act'),
    ('Judicature Act', 'ACT', r'Judicature Act'),
    ('Bail Act', 'ACT', r'Bail Act'),
    ('Bribery Act', 'ACT', r'Bribery Act'),
    ('Human Rights Commission Act', 'ACT', r'Human Rights Commission(?: of Sri Lanka)? Act'),
    ('Emergency Regulations', 'REGULATION_FAMILY', r'Emergency(?: \(Miscellaneous Provisions and Powers\))? Regulations?'),
    ('Supreme Court Rules', 'COURT_RULES_FAMILY', r'Supreme Court Rules?'),
    ('Prison Rules', 'RULES_FAMILY', r'Prisons? Rules'),
    ('Establishments Code', 'ADMINISTRATIVE_CODE', r'Establishments? Code'),
    ('Financial Regulations', 'ADMINISTRATIVE_REGULATIONS', r'Financial Regulations'),
    ('Public Administration Circulars', 'ADMINISTRATIVE_CIRCULAR_FAMILY', r'Public Administration Circulars?'),
    ('Staff Circulars', 'ADMINISTRATIVE_CIRCULAR_FAMILY', r'Staff Circulars?'),
    ('School Admission Circulars', 'ADMINISTRATIVE_CIRCULAR_FAMILY', r'School Admissions? Circulars?'),
    ('Government Circulars', 'ADMINISTRATIVE_CIRCULAR_FAMILY', r'Government Circulars?'),
    ('Departmental Circulars', 'ADMINISTRATIVE_CIRCULAR_FAMILY', r'Departmental Circulars?'),
    ('Circular No. 1389 (identify issuer from context)', 'NUMBERED_CIRCULAR', r'(?:PGIM )?Circular(?: No\.?)? ?1389'),
    ('Universities Act', 'ACT', r'(?:Universities|University) Act'),
    ('Education Ordinance', 'ORDINANCE', r'Education Ordinance'),
    ('Industrial Disputes Act', 'ACT', r'Industrial Disputes Act'),
    ('Trade Unions Ordinance', 'ORDINANCE', r'Trade Unions? Ordinance'),
    ('Trade Union Act (identity unresolved)', 'ACT', r'Trade Unions? Act'),
    ('Employees Provident Fund Act', 'ACT', r'Employees[\x27’]? Provident Fund Act'),
    ('Shop and Office Employees Act', 'ACT', r'Shop and Office Employees(?: \([^\n)]{1,70}\))? Act'),
    ('Wages Boards Ordinance', 'ORDINANCE', r'Wages Boards? Ordinance'),
    ('State Industrial Corporations Act', 'ACT', r'State Industrial Corporations Act'),
    ('State Agricultural Corporations Act', 'ACT', r'State Agricultural Corporations Act'),
    ('Insurance Corporation Act', 'ACT', r'Insurance Corporation Act'),
    ('Ceylon Petroleum Corporation Act', 'ACT', r'Ceylon Petroleum Corporation Act'),
    ('SJGH Board Act', 'ACT', r'(?:Sri Jay[ae]ward[ae]n[ae]?pura (?:General )?Hospital Board|SJGH Board|SJGH) Act'),
    ('Associated Newspapers of Ceylon special provisions legislation', 'ACT_OR_LAW', r'(?:Associated Newspapers of Ceylon (?:Ltd\.?|Limited)(?: \(Special Provisions\)| Special Provisions)?|ANCL) (?:Act|Law)'),
    ('Land Acquisition Act', 'ACT', r'Land Acquisition Act'),
    ('Land Reform Law', 'LAW', r'Land Reform Law'),
    ('Land Development Ordinance', 'ORDINANCE', r'Land Development Ordinance'),
    ('Crown Lands Ordinance', 'ORDINANCE', r'Crown Lands Ordinance'),
    ('State Lands Ordinance', 'ORDINANCE', r'State Lands Ordinance'),
    ('State Lands (Recovery of Possession) Act', 'ACT', r'State Lands \(Recovery of Possession\) Act'),
    ('National Environmental Act', 'ACT', r'National Environment(?:al)? Act'),
    ('Urban Development Authority Law', 'LAW', r'Urban Development Authority Law'),
    ('Urban Development Authority Act (as cited)', 'ACT', r'Urban Development Authority Act'),
    ('Fauna and Flora Protection Ordinance', 'ORDINANCE', r'Fauna and Flora Protection Ordinance'),
    ('Forest Ordinance', 'ORDINANCE', r'Forest Ordinance'),
    ('Antiquities Ordinance', 'ORDINANCE', r'Antiquities Ordinance'),
    ('Municipal Councils Ordinance', 'ORDINANCE', r'Municipal Councils? Ordinance'),
    ('Urban Councils Ordinance', 'ORDINANCE', r'Urban Councils? Ordinance'),
    ('Pradeshiya Sabha Act', 'ACT', r'Pradeshiya Sabhas? Act'),
    ('Provincial Councils Act', 'ACT', r'Provincial Councils Act'),
    ('Parliamentary Elections Act', 'ACT', r'Parliamentary Elections Act'),
    ('Presidential Elections Act', 'ACT', r'Presidential Elections Act'),
    ('Provincial Councils Elections Act', 'ACT', r'Provincial Councils Elections? Act'),
    ('Local Authorities Elections Ordinance', 'ORDINANCE', r'Local Authorities Elections Ordinance'),
    ('Referendum Act', 'ACT', r'Referendum Act'),
    ('Immigrants and Emigrants Act', 'ACT', r'(?:Immigrants and Emigrants|Immigration and Emigration) Act'),
    ('Citizenship Act', 'ACT', r'(?:Ceylon )?Citizenship Act'),
    ('Companies Ordinance', 'ORDINANCE', r'Companies Ordinance'),
    ('Companies Act', 'ACT', r'Companies Act'),
    ('Customs Ordinance', 'ORDINANCE', r'Customs Ordinance'),
    ('Excise Ordinance', 'ORDINANCE', r'Excise Ordinance'),
    ('Inland Revenue Act', 'ACT', r'Inland Revenue Act'),
    ('Finance Act', 'ACT', r'Finance Act'),
    ('Electricity Act', 'ACT', r'Electricity Act'),
    ('Motor Traffic Act', 'ACT', r'Motor Traffic Act'),
    ('Oaths Ordinance', 'ORDINANCE', r'Oaths Ordinance'),
    ('Gaming Ordinance', 'ORDINANCE', r'Gaming Ordinance'),
    ('Brothels Ordinance', 'ORDINANCE', r'Brothels Ordinance'),
    ('Contagious Diseases Ordinance', 'ORDINANCE', r'Contagious Diseases Ordinance'),
    ('Lepers Ordinance', 'ORDINANCE', r'Lepers Ordinance'),
    ('Newspapers Ordinance', 'ORDINANCE', r'Newspapers Ordinance'),
    ('Explosives Act', 'ACT', r'Explosives Act'),
    ('Turnover Tax Act', 'ACT', r'Turnover Tax Act'),
    ('Vagrants Ordinance', 'ORDINANCE', r'Vagrants Ordinance'),
    ('Mines and Minerals Act', 'ACT', r'Mines and Minerals Act'),
    ('Monetary Law', 'LAW', r'Monetary Law'),
    ('Tribunals and Inquiries Act', 'ACT_JURISDICTION_REVIEW', r'Tribunals and Inquiries Act'),
    ('Preventive Detention Act', 'ACT_JURISDICTION_REVIEW', r'Preventive Detention Act'),
    ('Societies Registration Act', 'ACT_JURISDICTION_REVIEW', r'Societies Registration Act'),
    ('Universal Declaration of Human Rights', 'INTERNATIONAL_DECLARATION', r'Universal Declaration of Human Rights|UDHR'),
    ('International Covenant on Civil and Political Rights', 'INTERNATIONAL_TREATY', r'International Covenant on Civil and Political Rights|ICCPR'),
    ('European Convention on Human Rights', 'REGIONAL_TREATY', r'European Convention (?:on|for the Protection of) Human Rights(?: and Fundamental Freedoms)?'),
    ('Convention against Torture', 'INTERNATIONAL_TREATY', r'Convention [Aa]gainst Torture'),
]

PATTERNS = [(name,kind,re.compile(r'\b(?:'+pattern.replace(' ',r'\s+')+r')\b',re.I)) for name,kind,pattern in SPECS]
NUMBER_TAIL = re.compile(r'[ \t]*,?[ \t]*(?:\([ \t]*)?(?:No\.?[ \t]*)?\d{1,4}(?:[/-]\d{1,4})?(?:[ \t]*,?[ \t]*of[ \t]*\d{4})?\)?',re.I)
GENERIC_TITLE = re.compile(r'\b[A-Z][A-Za-z\x27’-]*(?:\s+(?:[A-Z][A-Za-z\x27’-]*|of|the|and|for|to|in|\([A-Za-z ]{1,60}\))){0,11}\s+(?:Act|Ordinance|Code|Law|Regulations?|Rules?|Circular)\b')
NUMBERED = re.compile(r'\b(?:Act|Law|Ordinance|Circular|Gazette(?: Extraordinary)?)\s*,?\s*No\.?\s*\d+(?:[/-]\d+)*(?:\s+of\s+\d{4})?',re.I)
FOREIGN = re.compile(r'\b(?:India|Indian|England|English law|United Kingdom|United States|American|Pakistan|Bangladesh|South Africa|Australian)\b',re.I)
PRECEDENT = re.compile(r'\b[A-Z][\w.-]+\s+v\.?\s+[A-Z]|(?i:\bin that case\b)')
GENERIC_NOISE = re.compile(r'^(?:(?:The|This|That|These|Those|Said|Such|Any|An|A|Under|Although|By|In|No|Of|To|And|For|Every|Each)\s+)+(?:Act|Ordinance|Code|Law|Regulations?|Rules?|Circular)$|Judicial Review of Administrative Act|Rule of Law',re.I)
NON_INSTRUMENT = re.compile(r'^(?:(?:Sri )?Lanka|Administrative|Public|Common|English(?: Common)?|Roman Dutch|Roman-Dutch|Criminal|Constitutional|Supreme|State|Applicable|Faculty of|Courts? of|School of|Department of|International|Civil|Natural|Municipal) Law$',re.I)


def compact(text):return re.sub(r'\s+',' ',text).strip()


def overlapping(a,b):return a[0]<b[1] and b[0]<a[1]


def context(record,start,end):
    text=record['text'];a=text.rfind('\n',0,start)+1;b=text.find('\n',end)
    if b<0:b=len(text)
    snippet=text[max(a,start-230):min(b,end+380)]
    pages=record.get('pages',[])
    idx=bisect.bisect_right([p['start'] for p in pages],start)-1
    page=pages[idx] if idx>=0 else {}
    return {'offset_start':start,'offset_end':end,'raw_reference':text[start:end],
            'evidence':compact(snippet),'pdf_page':page.get('page'),'printed_page':page.get('printed_page'),
            'foreign_context':'REVIEW_FOREIGN_CONTEXT' if FOREIGN.search(snippet) else 'NOT_ESTABLISHED_BY_DETECTION',
            'precedent_context':'POSSIBLE_CITED_CASE_DISCUSSION' if PRECEDENT.search(snippet) else 'NOT_CLASSIFIED'}


def extract(record):
    text=record['text'];found=[]
    for name,kind,pattern in PATTERNS:
        for match in pattern.finditer(text):
            end=match.end();tail=NUMBER_TAIL.match(text,end)
            if tail:end=tail.end()
            found.append({'name':name,'kind':kind,'start':match.start(),'end':end,'match_end':match.end()})
    # Prefer the full title over a contained shorter alias, e.g. Code of Criminal Procedure Act.
    found.sort(key=lambda r:-(r['match_end']-r['start']))
    accepted=[]
    for item in found:
        if not any(overlapping((item['start'],item['match_end']),(a['start'],a['match_end'])) for a in accepted):accepted.append(item)
    accepted.sort(key=lambda r:r['start'])
    evidence=[{'law_group':r['name'],'instrument_type':r['kind'],**context(record,r['start'],r['end'])} for r in accepted]
    review=[];spans=[(a['start'],a['end']) for a in accepted]
    for pattern,reason in [(GENERIC_TITLE,'UNRECOGNIZED_TITLE'),(NUMBERED,'NUMBER_ONLY_IDENTITY_UNRESOLVED')]:
        for match in pattern.finditer(text):
            if any(overlapping(match.span(),span) for span in spans):continue
            title=compact(match.group())
            if re.search(r'Constitution|Constitutional',title,re.I) or GENERIC_NOISE.search(title) or NON_INSTRUMENT.search(title):continue
            end=match.end();tail=NUMBER_TAIL.match(text,end)
            if tail:end=tail.end()
            review.append({'candidate_reference':compact(text[match.start():end]),'review_reason':reason,**context(record,match.start(),end)})
            spans.append((match.start(),end))
    return evidence,review


def write_csv(path,rows,fields):
    with path.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)


def export(output):
    source=ROOT/'dataset/fundamental_rights'
    input_path=source/'cases_clean.jsonl'
    records=[json.loads(l) for l in input_path.read_text(encoding='utf-8').splitlines() if l.strip()]
    with (source/'manifest.csv').open(encoding='utf-8-sig') as f:manifest={r['case_id']:r for r in csv.DictReader(f)}
    if len(records)!=len(manifest) or {r['case_id'] for r in records}!=set(manifest):raise ValueError('FR source/manifest mismatch')
    mentions=[];review=[];cases=[]
    for r in sorted(records,key=lambda r:r['case_id']):
        hits,unknown=extract(r);m=manifest[r['case_id']]
        base={'case_id':r['case_id'],'case_name':r['case_name'],'report_year':m['year'],
              'source_text_file':m['source_clean_text_path'],'source_pdf_file':'dataset/fundamental_rights/'+m['pdf_path']}
        mentions.extend({**base,**h,'applicability':'MENTION_ONLY_NOT_ESTABLISHED'} for h in hits)
        review.extend({**base,**u} for u in unknown)
        cases.append({**base,'recognized_law_groups':' | '.join(sorted({h['law_group'] for h in hits})),
                      'recognized_group_count':len({h['law_group'] for h in hits}),'mention_count':len(hits),'additional_review_candidates':len(unknown)})
    grouped=defaultdict(list)
    for r in mentions:grouped[r['law_group']].append(r)
    inventory=[]
    for name,hits in grouped.items():
        ids=sorted({h['case_id'] for h in hits});examples={}
        for hit in hits:examples.setdefault(hit['case_id'],hit)
        sample=list(examples.values())[:3]
        inventory.append({'law_group':name,'instrument_type':hits[0]['instrument_type'],'cases_mentioning':len(ids),
            'mention_count':len(hits),'cases_with_foreign_context_flags':len({h['case_id'] for h in hits if h['foreign_context']=='REVIEW_FOREIGN_CONTEXT'}),
            'case_ids':' | '.join(ids),'example_case_names':' | '.join(h['case_name'] for h in sample),
            'example_evidence':' | '.join(h['evidence'] for h in sample),
            'identity_status':'TITLE_GROUP_NOT_UNIQUE_INSTRUMENT_OR_VERSION','applicability':'MENTION_ONLY_NOT_ESTABLISHED'})
    inventory.sort(key=lambda r:(-r['cases_mentioning'],r['law_group']))
    output.mkdir(parents=True,exist_ok=True)
    write_csv(output/'other_laws_inventory.csv',inventory,list(inventory[0]))
    write_csv(output/'other_law_mentions.csv',mentions,list(mentions[0]))
    write_csv(output/'case_other_laws.csv',cases,list(cases[0]))
    write_csv(output/'unresolved_law_references.csv',review,list(review[0]) if review else ['case_id','candidate_reference','review_reason'])
    summary={'generated_at':datetime.now(timezone.utc).isoformat(),'cases_scanned':len(records),
        'recognized_title_groups':len(inventory),'cases_with_recognized_titles':sum(c['recognized_group_count']>0 for c in cases),
        'recognized_mentions':len(mentions),'additional_review_candidates':len(review),
        'instrument_type_groups':dict(Counter(r['instrument_type'] for r in inventory)),
        'input_sha256':{str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in [input_path,source/'manifest.csv',Path(__file__)]},
        'scope':'Non-Constitution instrument references anywhere in the selected FR case texts, including headnotes and cited-case discussion.',
        'limitations':['This is a candidate reference inventory, not a determination that these laws applied or were valid at the incident date.',
            'Title groups can combine several numbers, editions, amendment years or jurisdictions. Inspect the raw reference and context.',
            'Emergency regulations and circulars are grouped as families; no unique instrument or version is inferred.',
            'Foreign-context flags are heuristic. Unflagged does not establish Sri Lankan jurisdiction.',
            'Titles not covered by the observed alias catalogue are preserved as review candidates; OCR and abbreviated or unnamed references may still be missed.',
            'Bare section/rule numbers and common-law doctrines are not exhaustively extracted. Report year is not incident year.',
            'No database presence or temporal coverage checks are performed and no data is imported into PostgreSQL.']}
    (output/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
    return summary


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output',type=Path,default=ROOT/'dataset/fundamental_rights/other_laws')
    print(json.dumps(export(parser.parse_args().output),indent=2))
