"""Render the dated FR law availability audit from its accompanying evidence JSON."""
from __future__ import annotations
import csv,json,re
from collections import Counter
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet,ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (SimpleDocTemplate,Paragraph,Spacer,Table,TableStyle,
    PageBreak,KeepTogether,CondPageBreak)

HERE=Path(__file__).resolve().parent
STEM='FR_Laws_Amendments_Public_Availability_2026-12-14'
NAVY=colors.HexColor('#17324D');TEAL=colors.HexColor('#087E8B')
GREY=colors.HexColor('#526170');LIGHT=colors.HexColor('#EDF4F7')
STYLES=getSampleStyleSheet()
STYLES.add(ParagraphStyle(name='TitleCustom',fontName='Helvetica-Bold',fontSize=27,leading=33,textColor=NAVY,spaceAfter=18))
STYLES.add(ParagraphStyle(name='Sub',fontSize=12,leading=18,textColor=GREY,spaceAfter=12))
STYLES.add(ParagraphStyle(name='BodyCustom',fontSize=9,leading=13,spaceAfter=7,textColor=colors.HexColor('#243444')))
STYLES.add(ParagraphStyle(name='SmallCustom',fontSize=7.5,leading=10,spaceAfter=5))
STYLES.add(ParagraphStyle(name='TableCustom',fontSize=7.1,leading=9.5,spaceAfter=0))
STYLES.add(ParagraphStyle(name='HeadCustom',fontName='Helvetica-Bold',fontSize=14,leading=18,textColor=NAVY,spaceBefore=11,spaceAfter=8,keepWithNext=True))
STYLES.add(ParagraphStyle(name='SectionCustom',fontName='Helvetica-Bold',fontSize=19,leading=24,textColor=NAVY,spaceAfter=12))

def p(text,style='BodyCustom'):return Paragraph(text,STYLES[style])
def esc(text):return escape(str(text))
def link(url,label):return '<link href="'+escape(url,{'"':'&quot;'})+'" color="#087E8B">'+esc(label)+'</link>'
def table(rows,widths,header=True):
    data=[[p(str(cell),'TableCustom') for cell in row] for row in rows]
    t=Table(data,colWidths=widths,repeatRows=1 if header else 0,hAlign='LEFT')
    commands=[('VALIGN',(0,0),(-1,-1),'TOP'),('LEFTPADDING',(0,0),(-1,-1),6),('RIGHTPADDING',(0,0),(-1,-1),6),('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6),('LINEBELOW',(0,0),(-1,-1),.3,colors.HexColor('#D8E1E8'))]
    if header:commands += [('BACKGROUND',(0,0),(-1,0),LIGHT)]
    t.setStyle(TableStyle(commands));return t

def footer(canvas,doc):
    canvas.saveState();w,h=A4
    canvas.setStrokeColor(colors.HexColor('#CBD6DF'));canvas.line(19*mm,17*mm,w-19*mm,17*mm)
    canvas.setFont('Helvetica',7);canvas.setFillColor(GREY)
    canvas.drawString(19*mm,12*mm,'FR legislation | Public availability audit | 14 December 2026')
    canvas.drawRightString(w-19*mm,12*mm,str(doc.page));canvas.restoreState()

def main():
    data=json.loads((HERE/(STEM+'.json')).read_text(encoding='utf-8'))
    stats=data['summary'];categories=data['categories'];documents=data['official_documents']
    story=[Spacer(1,12*mm),p('FUNDAMENTAL RIGHTS RESEARCH','Sub'),
      p('Laws, amendments<br/>and public availability','TitleCustom'),
      p('An evidence-based collection report for the legislation database','Sub'),
      p('<b>Cutoff and assessment date: 14 December 2026</b>'),
      p('Scope: all <b>89 title categories</b> found in <b>813 FR case texts</b>. The category inventory includes statutes, historical laws, circular/rule families, international instruments and foreign-law references.'),Spacer(1,7*mm)]
    story.append(table([['Categories reviewed','Official records checked','English PDFs verified'],['89',str(stats['official_records']),str(stats['english_pdfs'])]],[57*mm]*3))
    story += [Spacer(1,8*mm),p('<b>Finding:</b> public material supports a substantial extension of the legislation collection. However, downloadable texts and catalogue entries do not establish a complete historical amendment chain for every category.'),
      p('This report lists the history identifiers actually located, verifies document access where possible, and shows the remaining gaps. It does <b>not</b> certify that every amendment through the cutoff has been identified. No legislation was imported into the database.'),
      p('Read the availability matrix first, then the numbered category dossiers. The appendix records every matched official document and its tested language availability. Links in this PDF open the underlying sources.'),
      Spacer(1,8*mm),p('Prepared from the refreshed FR inventory, official publisher records, agency sources and historical/consolidated texts. Counts are evidence-based lower bounds, not a claim of nationwide archive completeness.','SmallCustom'),PageBreak()]
    story.append(p('1. What is available?','SectionCustom'))
    missing=stats['official_records']-stats['english_pdfs']-stats['other_only_pdfs']
    story.append(table([
      ['Measure','Result','What the denominator means'],
      ['Title categories reviewed','89 / 89','Every category in the refreshed inventory has a dossier.'],
      ['Official catalogue records retrieved',str(stats['catalogue_records']),'The live Acts catalogue returned records dated 1980–2026. This is not every historical enactment.'],
      ['Matched official records',str(stats['official_records']),'Principal laws, direct amendments, consequential/special-provisions leads and linked replacements.'],
      ['English PDF downloads verified',str(stats['english_pdfs'])+' / '+str(stats['official_records']), 'PDF bytes were downloaded and parsed. Scanned PDFs may still require OCR.'],
      ['Additional records verified in Sinhala/Tamil',str(stats['other_only_pdfs']),'These have a checked non-English copy but no verified English copy in this catalogue check.'],
      ['Matched records with a verified PDF in any tested language',str(stats['english_pdfs']+stats['other_only_pdfs'])+' / '+str(stats['official_records']),'This measures access to the matched catalogue records, not complete amendment-chain coverage.'],
      ['No verified PDF in the catalogue check',str(missing),'See appendix: absent file links or retrieval failures are different from proof of public unavailability.'],
      ['Distinct statutory number/year references identified',str(stats['identified_references']),'Includes references from historical schedules that lack a standalone document in the checked catalogue. Shared omnibus references count once here.'],
      ['Complete historical chains certified','0','A full original-to-cutoff, commencement-aware audit has not been completed.']
    ],[64*mm,27*mm,80*mm]))
    story += [Spacer(1,5*mm),p('Do not interpret the English-download ratio as “percentage of all amendments available”. The full denominator is unknown for broad families and incompletely indexed historical laws. A consolidated text may be readable even when individual amending Acts are missing from the checked catalogue.'),
      p('The 89 categories are not 89 unique domestic laws. Crown Lands and State Lands may describe the same numbered instrument under different names; Finance, Companies and Inland Revenue cover multiple regimes; foreign/treaty categories need separate jurisdictions. The 3,558 unresolved references in the refreshed extraction review file are outside this 89-category audit.'),PageBreak()]
    story.append(p('2. Method and interpretation','SectionCustom'))
    paragraphs=[
      '<b>1. Scope and identity.</b> Used other_laws_inventory.csv from the 813-case refresh. Read case evidence for ambiguous labels, especially Companies, Finance, Inland Revenue, Trade Union and foreign-law references.',
      '<b>2. Historical schedules.</b> Read publicly accessible agency, consolidated and revised-edition texts. Extracted their displayed principal/amendment identifiers. These editorial schedules are discovery evidence, not a guarantee that every number is correctly classified or every subsequent change is included.',
      '<b>3. Current official cross-check.</b> Queried the Government Printer’s live Acts catalogue through 14 December 2026, then matched titles and number/year references. This also found omnibus amendments, spelling variants and successor laws. The latest catalogue record returned is dated '+esc(stats['latest_catalogue_date'])+'. Absence from a catalogue is not proof of non-enactment.',
      '<b>4. Document access.</b> Downloaded the listed English PDFs and checked that they parse as PDFs. Where English was not listed, tested one available Sinhala or Tamil copy. “Verified PDF” means file access and basic structural integrity; it does not mean every page was legally authenticated, OCR-corrected or compared across languages.',
      '<b>5. Other sources.</b> Supplemented missing/broken links with issuing agencies, Parliament, historical reproductions and UN/European/Indian/UK sources. A failed automated request, TLS failure or 403 is labelled as an access limitation, not a claim that the document is unavailable to the public.',
      '<b>6. Remaining completeness limits.</b> The catalogue begins in 1980; older source schedules vary in cutoff. The review does not exhaustively enumerate all historical Gazettes, commencement orders, repeal/savings provisions, indirect amendments or every instrument in a circular/rule family. Bills and reform proposals are not enacted amendments.',
      '<b>7. Years versus operative dates.</b> The year in an Act number identifies enactment, not necessarily when every provision operated. Store certification, publication, commencement, retrospective application, expiry and repeal dates separately. A single amendment can change provisions on different dates.'
    ]
    story.extend(p(x) for x in paragraphs)
    story.append(p('Availability codes used below','HeadCustom'))
    story.append(table([['Code','Meaning'],['EN','An English PDF at the official catalogue link was downloaded and parsed.'],['SI / TA','A Sinhala / Tamil PDF was verified; no English copy was verified in that catalogue record.'],['L','An official listing exists, but no PDF was verified in the checked languages.'],['H','Identifier found in a historical/consolidated schedule or other cited evidence; no matched standalone official record was established.'],['P / R','Principal or successor/replacement identifier, not automatically an amending Act.'],['N/A','The category is a family, treaty, declaration or unresolved identity; a single Act-chain count would be misleading.']],[26*mm,145*mm]))
    story.append(PageBreak())
    story.append(p('3. Changes that affect collection decisions','SectionCustom'))
    findings=[
      ('National Environmental Act','The identified chain extends from 47/1980 through amendments 56/1988, 53/2000 and 15/2026. Stopping at a 2000-era compilation would omit the recent amendment.', 'https://www.env.gov.lk/web/images/2026/NENVACTs/NATIONAL_ENVIRONMENTAL_AMENDMENT_ACT_ENGLISH.pdf'),
      ('Universities and Judicature','Official records include Universities amendment 2/2026 and Judicature amendments 8/2026 and 23/2026. These need to be checked in addition to the older consolidation schedules.','https://documents.gov.lk/web/acts'),
      ('Companies: commencement matters','Companies amendment 12/2025 was followed by Gazette 2480/47 appointing 30 March 2026 for its operative provisions. Certification and commencement must not be treated as the same event.','https://documents.gov.lk/api/content-file-proxy?file=%2Fextra-gazette-content%2F2480-47_E_1784568049.pdf'),
      ('Inland Revenue: two case-relevant regimes','The case evidence includes 10/2006 and 24/2017. IRD lists separate amendments for each. Its consolidation of the 2017 Act stops at 31 March 2025, while an 11/2026 amendment is separately listed.','https://www.ird.gov.lk/en/publications/sitepages/acts.aspx?menuid=1601'),
      ('Repealed laws still matter for historical cases','Bribery and Monetary Law require links to their 2023 successor Acts, including savings and transitional rules. Their old texts should remain available for case-date research.','https://www.srilankalaw.lk/anti-corruption-act/'),
      ('A Bill is not an amendment','The located 2026 Protection of the State from Terrorism document is a Bill. It is excluded from the enacted amendment counts. A proposal to repeal the PTA cannot be treated as an operative repeal.','https://www.moj.gov.lk/images/Gazette/Ministry/09-29/Terrorism_act-Eng.pdf'),
      ('Prison Rules: the original is much older','The 2022 amending Gazette identifies the baseline as Gazette 7093 of 19 March 1920. One accessible 2022 amendment does not establish the full intervening chain.','https://srilankabrief.org/wp-content/uploads/2022/10/Prison-rules-changed-2288-15_E.pdf')]
    for title,body,url in findings:
        story.append(p(esc(title),'HeadCustom'));story.append(p(esc(body)+' '+link(url,'Source')))
    story.append(PageBreak())
    story.append(p('4. Category availability matrix','SectionCustom'))
    story.append(p('“Refs” counts identified statutory number/year references in the dossier, including principal and replacement identifiers. “Official EN / other” counts verified official PDFs among that category’s matched records. The same omnibus Act may appear in several categories; category totals must not be summed as unique documents.'))
    matrix=[['No. / category','Cases','Refs','Official EN / other / listed','Assessment']]
    for c in categories:
        matrix.append([str(c['id'])+'. '+esc(c['law_group']),str(c['cases']),str(len(c['history'])) if c['is_statutory'] else 'N/A',f"{c['english_count']} / {c['other_count']} / {c['official_count']}",esc(c['assessment'])])
    story.append(table(matrix,[75*mm,12*mm,12*mm,35*mm,37*mm]))
    story.append(PageBreak())
    story.append(p('5. Category dossiers','SectionCustom'))
    story.append(p('The identifiers below are ordered by year, then number. They are an evidence-backed history inventory, not a claim that each group forms one continuous chain. “P/R” marks identified principal/successor Acts. Read each identity note before importing. Direct PDF links show the tested language; H items need standalone-source discovery.'))
    for c in categories:
        story.append(CondPageBreak(70*mm))
        story.append(p(f"{c['id']:02d}. {esc(c['law_group'])}",'HeadCustom'))
        story.append(p(f"<b>Case coverage:</b> {c['cases']} cases. <b>Category:</b> {esc(c['instrument_type'])}. <b>Assessment:</b> {esc(c['assessment'])}.",'SmallCustom'))
        story.append(p('<b>Identity / baseline:</b> '+esc(c['principal'])))
        if c['is_statutory']:
            story.append(p(f"<b>Document coverage:</b> {len(c['history'])} history identifiers located; {c['official_count']} matched official records. Verified PDFs: {c['english_count']} English and {c['other_count']} additional Sinhala/Tamil. {c['official_count']-c['english_count']-c['other_count']} matched records have no verified file. Additional texts or compilations may be available at the sources below."))
            values=[]
            for h in c['history']:
                label=h['citation']+(' P/R' if h['principal_or_replacement'] else '')+' ['+h['status']+']'
                values.append(link(h['url'],label) if h['url'] else esc(label))
            story.append(p('<b>Located history identifiers:</b> '+('; '.join(values) if values else 'No reliable numbered schedule established.')+'.','SmallCustom'))
        else:
            story.append(p('<b>Amendment-chain coverage:</b> N/A until the exact instruments/jurisdiction are resolved, or because this category is not an ordinary domestic Act chain. No family-wide completeness percentage is claimed.'))
        story.append(p('<b>Findings and gaps:</b> '+esc(c['note'])))
        for s in c['sources']:
            label=s['label']+' — '+s['status']
            story.append(p(link(s['url'],label),'SmallCustom'))
        story.append(Spacer(1,3*mm))
    story.append(PageBreak())
    story.append(p('6. What to add to the legislation database','SectionCustom'))
    for title,body in [
      ('Resolve identities first','Create stable instrument IDs using jurisdiction, instrument type, number and year. Treat historical renames as aliases only when evidence supports them. Split Finance, Companies, Inland Revenue and Electricity into their actual principal regimes. Keep circulars, treaties and foreign laws separate.'),
      ('Collect principal and amending documents separately','Store the original file, publisher/source URL, language, download date, checksum, document type and access status. A consolidation is a dated source snapshot; it must not silently replace all original amending documents.'),
      ('Record the amendment relationship','Link each amending instrument to its actual parent and affected provisions. Capture insertion, substitution, repeal, renumbering and savings rules. Omnibus Acts can amend several parents. Verify that a title/schedule match is the correct relationship before applying it.'),
      ('Build a dated chain, not a year label','Maintain certified_on, published_on and provision-level effective_from/effective_to. Include commencement Gazettes, retroactive rules and transitional exceptions. Reconstruct the version appropriate to the incident date, not automatically the judgment year.'),
      ('Expose gaps explicitly','Use states such as principal_missing, amendment_identified_text_missing, English_missing, commencement_unverified and parent_identity_unresolved. An unresolved gap should block a claim that a reconstructed historical version is complete.'),
      ('Suggested collection order','Start with the frequently cited Code of Criminal Procedure, Penal Code, Police Ordinance and Public Security Ordinance. Then take compact identifiable chains such as National Environmental, Universities, PTA and Human Rights Commission. Handle circular/rule families case by case and foreign/treaty categories in their own collections.')]:
        story.append(p(title,'HeadCustom'));story.append(p(body))
    story += [p('No database change was made during this audit. The accompanying CSV files provide a collection queue and the evidence JSON supports regenerating this report.'),PageBreak()]
    story.append(p('Appendix A. Official document access ledger','SectionCustom'))
    story.append(p('These are publisher catalogue titles, including spelling errors. A record matched by an editorial schedule may be an omnibus or consequential change; the title alone does not prove the exact parent relationship. Dates below are publisher listing dates, not universally verified commencement dates. “Other” means one Sinhala/Tamil PDF was tested; all language versions were not compared.'))
    ledger=[['Number / date','Publisher title','Verified access','Related categories']]
    for d in documents:
        status='EN' if d['english_verified'] else d['other_language'] if d['other_verified'] else 'No verified PDF'
        access=link(d['best_url'],status) if d['best_url'] else esc(status)
        ledger.append([esc(d['citation'])+'<br/>'+esc(d['date']),esc(d['title']),access,', '.join(str(x) for x in d['category_ids'])])
    story.append(table(ledger,[25*mm,99*mm,24*mm,23*mm]))
    story += [Spacer(1,6*mm),p('Appendix B. Reproducibility','SectionCustom'),
      p('Inventory source: dataset/fundamental_rights/other_laws/other_laws_inventory.csv. The full assessment includes every current row. Source fingerprints, public URLs, history references and access outcomes are stored in the accompanying JSON and CSV files. Research copies of page text remain in the ignored local cache; third-party full texts are not reproduced in this report.'),
      p('Inventory SHA-256: '+esc(data['inventory_sha256']),'SmallCustom'),
      p('Official source: '+link('https://documents.gov.lk/web/acts','Department of Government Printing — Acts catalogue')+'.'),
      p('The report is an availability audit for a research dataset. It does not establish that each detected law applied to each case, or that a proposed database would yet answer historical-law questions without gaps.')]
    doc=SimpleDocTemplate(str(HERE/(STEM+'.pdf')),pagesize=A4,rightMargin=19*mm,leftMargin=19*mm,topMargin=19*mm,bottomMargin=23*mm,title='FR laws: amendments and public availability — 14 December 2026',author='Legal Lense Research',pageCompression=1)
    doc.build(story,onFirstPage=footer,onLaterPages=footer)
    print(HERE/(STEM+'.pdf'))

if __name__=='__main__':main()
