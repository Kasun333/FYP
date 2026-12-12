# Public availability of non-Constitution laws cited in the FR dataset

Assessment date: **11 December 2026**  
Scope: the **87 title groups** in [other_laws_inventory.csv](../../dataset/fundamental_rights/other_laws/other_laws_inventory.csv), extracted from **344 selected cases**.

## Answer

**Yes: public sources exist for much of this material, so extending the legislation dataset is feasible. However, this check does not establish that every original instrument, amendment, commencement order and historical version is publicly obtainable.**

A public consolidated text is a useful source snapshot. It does not by itself establish what a section said on an earlier incident date. The database should expose missing history instead of silently selecting a newer text.

This is an availability and feasibility report only. No legislation has been imported into PostgreSQL, no schema has been changed, and no existing dataset has been overwritten.

| Result for inventory groups | Count |
|---|---:|
| Partial source coverage | 6 |
| Text source located | 75 |
| Specific original not located | 3 |
| Identity needs resolution | 3 |
| Total assessed | 87 |

These counts concern **groups**, not unique Acts or verified complete documents. A group may combine editions, jurisdictions or several circulars. A located source may be a revised text rather than the original. **No group has been certified as having a complete historical chain in this report.**

## What was checked

- Existing inventory titles, mention counts and selected case passages were inspected.
- Public text pages, PDFs, official document collections and indexed document extracts were examined. Access findings distinguish a readable source from an index or search lead where material.
- Official publishers and issuing institutions are preferred. Public copies on legal publishers, university libraries and repositories are identified as secondary sources.
- This was document discovery, not a page-by-page authenticity audit or an exhaustive amendment search.
- The inventory is based on mentions, including discussion of earlier or foreign cases; it is not a verified list of laws applied by the court.
- The separate [1,023 unresolved reference candidates](../../dataset/fundamental_rights/other_laws/unresolved_law_references.csv) were **not individually audited**. They can include additional laws, duplicates and extraction noise.
- Public discoverability is not a guarantee of unrestricted automated collection or an open licence for a publisher's annotations. Login/subscription conditions and source terms need checking when collection begins.

## Public sources and their limits

| Source | Useful material | Availability finding |
|---|---|---|
| [Department of Government Printing](https://documents.gov.lk/home) | Official Acts, amending Acts, weekly and extraordinary Gazettes | Official documents and indexed annual lists were found. Some listing URLs could not be opened by this research tool. Do not infer that every year or Act number is covered. An example [official 2017 amending Act](https://www.documents.gov.lk/view/acts/2017/10/21-2017_E.pdf) is publicly indexed. |
| [Parliament-hosted SJGH Act](https://www.parliament.lk/uploads/acts/gbills/english/3182.pdf) and [Urban Councils text](https://www.parliament.lk/files/ca/18.%20Urban%20Councils%20Ordinance.pdf) | Official-hosted enactments and compilations | Individual sources found; a failed request to the Acts listing does not make these documents unavailable. Verify each PDF's edition and document type. |
| [Public Administration circular search](https://pubad.gov.lk/web/index.php?lang=en&option=com_circular&view=circulars) | Circulars and amendments to the Establishments Code | A searchable official collection is public. This is not a completeness guarantee for old circulars or circulars from other employers. |
| [Supreme Court rules compilation](https://supremecourt.lk/wp-content/uploads/2025/09/SUPREME-COURT-RULES-COMPILED-BY-BASL-.pdf) | Court rules and commencement notifications | A BASL compilation hosted by the Court is public. Separate its component instruments and corroborate with Gazette originals where available. |
| [CEA Acts and regulations](https://www.cea.lk/web/law-policy-and-institutional-arrangement-for-eia-in-sri-lanka?id=130&lang=en), [UGC amendment directory](https://www.ugc.ac.lk/downloads/Policy/), [Department of Labour](https://labourdept.gov.lk/extraordinary-gazettes-the-wages-boards-ordinance/) | Agency-specific Acts, amendments and subsidiary instruments | Useful official sources. CEA contents were visible in search evidence, but direct opening met a verification challenge. Published lists may lag later enactments. |
| [National Library: indexed 1973 Gazette](https://diglib.natlib.lk/bitstream/handle/123456789/55929/280_CEYLON%20GOVERNMENT%20GAZETTE_1973-AUGUST_71-1_I-SEC-I_04-08-1973_EX_E.pdf?isAllowed=y&sequence=3) | Scans of older official publications | An older official scan was found in search evidence. The library homepage denied automated access during this check. This is a collection lead, not proof that the complete archive can be downloaded. |
| [LankaLaw revised enactments index](https://lankalaw.net/legislative-enactments/ceylon-legislative-enactments-1980/) | Historical revised editions and individual text copies | Several individual PDFs/HTML texts were readable. The [2024 consolidated collection](https://lankalaw.net/legislations/acts-and-laws/consolidated-acts-2024/) displayed a login requirement. Do not assume the whole collection is freely accessible. |
| [Laws of Sri Lanka / Blackhall](https://www.srilankalaw.lk/) | Consolidated and annotated text pages | Many individual text pages were readable through the research browser. The publisher also advertises subscription access. Access, edition cutoff and collection terms need confirmation; it is not an official publisher. |
| [UNHCR Refworld: 1993 Emergency Regulations](https://www.refworld.org/legal/decreees/natlegbod/1993/38870) | A historical regulation text attributed to national authorities | Useful for a specific historical gap; not a complete emergency-regulations archive. |

The earlier [source discovery report](phase1_source_discovery_report.md) remains useful background, but blanket statements that older Gazettes are unavailable online should not be carried forward. The National Library and individual institutional/repository copies provide some older material. Their existence still does not establish continuous coverage.

## Availability for every inventory group

**Status meanings**

- **TEXT LOCATED:** at least one public text source was found through page/PDF access or indexed document text. Completeness, authenticity, exact incorporation cutoff and the entire amendment history remain unverified.
- **PARTIAL:** examples, a subset of the family, amendments without the original, or a public collection/listing were found.
- **RESOLVE:** the title needs an exact identity, issuer, number/year or jurisdiction before the correct chain can be built.
- **NOT LOCATED:** the specific standalone original was not established in this check. This does **not** mean it is unavailable everywhere or inaccessible through an archive request.
- **FOREIGN / INTERNATIONAL:** keep jurisdiction and legal role separate from Sri Lankan domestic legislation.

“Cases” is the number of distinct cases where the title was detected, **not** how many cases legally applied it.

| Inventory title | Cases | Availability | Public source or evidence | Amendment/history work still required |
|---|---:|---|---|---|
| Emergency Regulations | 64 | PARTIAL | [1993 Regulations on Refworld](https://www.refworld.org/legal/decreees/natlegbod/1993/38870); [Printer Gazette archive](https://www.documents.gov.lk/view/gz/find_gazette.html) | Some historical sets are public, not a complete family. Require exact Gazette, parent power, commencement, amendments, rescission/expiry and any relevant proclamation. |
| Code of Criminal Procedure Act | 55 | TEXT LOCATED | [Secondary text](https://www.srilankalaw.lk/code-of-criminal-procedure-act/); [1985 amendment (Parliament)](https://www.parliament.lk/uploads/acts/gbills/english/3301.pdf) | Separate the principal enactment from amendment Acts; one located amendment does not establish the complete chain. |
| Establishments Code | 44 | TEXT LOCATED / PARTIAL HISTORY | [Official updated Volume I](https://www.pubad.gov.lk/web/images/contents/e_code/establishments-code-volume-i-2013-updated-2022-12-31-e.pdf); [Official editions explanation](https://pubad.gov.lk/web/index.php?id=20&lang=en&limitstart=2&option=com_content&view=category) | Separate volumes/editions and dated circular changes. The opened newer snapshot cannot alone prove wording in the 1970s–1990s. |
| Penal Code | 35 | TEXT LOCATED | [Revised-edition scan](https://lankalaw.net/wp-content/uploads/2024/03/pc25130.pdf) | The scan lists amendments, including 1980. It is a revised snapshot, not the original 1883 wording or proof of later completeness. |
| Public Security Ordinance | 28 | TEXT LOCATED | [Revised-edition scan](https://lankalaw.net/wp-content/uploads/2024/03/ps51233.pdf) | Build the parent Ordinance chain separately from each emergency proclamation and regulation made under it. |
| Supreme Court Rules | 28 | TEXT LOCATED / PARTIAL HISTORY | [Compilation hosted by Supreme Court](https://supremecourt.lk/wp-content/uploads/2025/09/SUPREME-COURT-RULES-COMPILED-BY-BASL-.pdf) | The compilation includes a commencement notification for parts of the 1990 Rules. Earlier rule sets and every later amendment still need checking. |
| Criminal Procedure Code | 25 | TEXT LOCATED / RESOLVE | [Older Code text](https://lankalaw.net/wp-content/uploads/2025/02/1956Y1V20C.html) | Identify whether each case means the older Code, the 1979 Act by shorthand, or a foreign Code. Do not merge these automatically. |
| Public Administration Circulars | 24 | PARTIAL | [Official circular search](https://pubad.gov.lk/web/index.php?lang=en&option=com_circular&view=circulars) | Public searchable collection; locate each number, issuer, date, revision and withdrawal. It does not prove every historical circular is present. |
| Police Ordinance | 19 | TEXT LOCATED | [Ministry of Defence text](https://www.defence.lk/Publication/police_act); [Secondary text](https://www.srilankalaw.lk/police-ordinance/) | Capture the amendment schedule and individual amending texts; do not treat the hosted compilation as a dated historical original. |
| Civil Procedure Code | 14 | TEXT LOCATED | [Revised-edition scan](https://lankalaw.net/wp-content/uploads/2024/03/cpc105233.pdf) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Universities Act | 14 | TEXT LOCATED | [Secondary text](https://www.srilankalaw.lk/universities-act/); [UGC amendment PDFs](https://www.ugc.ac.lk/downloads/Policy/) | Official UGC index includes amendment documents. Confirm the complete sequence and commencement separately. |
| European Convention on Human Rights | 10 | TEXT LOCATED — INTERNATIONAL | [Official ECHR text and protocols](https://www.echr.coe.int/european-convention-on-human-rights) | Keep separate from Sri Lankan legislation. Protocols and their entry-into-force dates matter; citation does not establish domestic application. |
| International Covenant on Civil and Political Rights | 10 | TEXT LOCATED — INTERNATIONAL | [OHCHR treaty PDF](https://www.ohchr.org/sites/default/files/ccpr.pdf) | Treaty identity, state participation and optional protocols need separate records. Do not confuse a treaty citation with domestic implementing legislation. |
| Prevention of Terrorism Act | 10 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/prevention-of-terrorism-temporary-provisions-act/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Universal Declaration of Human Rights | 10 | TEXT LOCATED — DECLARATION | [Official UN text](https://www.un.org/en/about-us/universal-declaration-of-human-rights) | A declaration, not a Sri Lankan Act or an ordinary Act-amendment chain. |
| Companies Act | 9 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/companies-act/) | Resolve the exact enactment and historical edition; audit amendments, later replacement/repeal and savings instead of treating a current compilation as the case-date text. |
| Bribery Act | 8 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/bribery-act/) | Resolve the exact enactment and historical edition; audit amendments, later replacement/repeal and savings instead of treating a current compilation as the case-date text. |
| Companies Ordinance | 8 | TEXT LOCATED | [Older Ordinance text](https://lankalaw.net/wp-content/uploads/2025/02/1956Y6V145C.html) | Keep this historical instrument separate from later Companies Acts; establish repeal, replacement and savings for the relevant date. |
| Interpretation Ordinance | 8 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/interpretation-ordinance/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Insurance Corporation Act | 7 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/insurance-corporation-act/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| National Environmental Act | 7 | TEXT LOCATED | [Secondary text](https://www.srilankalaw.lk/national-environmental-act/); [CEA Acts and regulations](https://www.cea.lk/web/law-policy-and-institutional-arrangement-for-eia-in-sri-lanka?id=130&lang=en) | CEA search evidence lists the principal Act and 1988/2000 amendments; direct access challenged. A newer Printer index also lists a 2026 amendment: do not stop at the older agency list. |
| Evidence Ordinance | 6 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/evidence-ordinance/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Human Rights Commission Act | 6 | TEXT LOCATED | [Official HRCSL Act PDF](https://www.hrcsl.lk/wp-content/uploads/2020/01/HRC-Act.pdf) | Section 1 requires an appointed-date Gazette order. Certification alone cannot establish commencement. |
| Prisons Ordinance | 6 | TEXT LOCATED | [Revised-edition scan](https://lankalaw.net/wp-content/uploads/2024/03/p66167.pdf); [Public academic copy](https://hrlibrary.umn.edu/research/srilanka/statutes/Prisons_Ordinance.pdf) | Audit Ordinance amendments separately from rules and standing orders. Use the academic copy as a secondary source; confirm the scan edition. |
| Convention against Torture | 5 | TEXT LOCATED — INTERNATIONAL | [OHCHR treaty PDF](https://www.ohchr.org/sites/default/files/cat.pdf) | Keep treaty text and participation separate from any domestic implementing Act; verify the instrument meant in each passage. |
| Courts Ordinance | 5 | TEXT LOCATED | [Courts and Their Powers, older edition](https://lankalaw.net/wp-content/uploads/2025/02/1956Y1V6C-1.html) | Resolve the cited edition and later repeal/replacement; a historical public text is not evidence of current operation. |
| Crown Lands Ordinance | 5 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/crown-lands-ordinance/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Customs Ordinance | 5 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/customs-ordinance/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Education Ordinance | 5 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/education-ordinance/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Finance Act | 5 | TEXT LOCATED / RESOLVE | [Finance Act 1963 example](https://www.srilankalaw.lk/finance-act-1963/) | Finance Act is not a unique identity. Extract the Act number and year from each case before collecting its amendments. |
| Financial Regulations | 5 | TEXT LOCATED / PARTIAL HISTORY | [Treasury Financial Regulations 1992](https://treasury.gov.lk/si/api/file/88bd6063-fe94-40b7-aa3d-d83196eb7f92) | The foreword describes a revised edition and subsequent amendments; authority text requires a Gazette commencement date. Older editions and the commencement order need collection. |
| Judicature Act | 5 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/judicature-act/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Land Acquisition Act | 5 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/land-acquisition-act/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Municipal Councils Ordinance | 5 | TEXT LOCATED | [Secondary text](https://www.srilankalaw.lk/municipal-councils-ordinance-2/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Staff Circulars | 5 | NOT LOCATED / RESOLVE | Case evidence is available; standalone originals were not established in this check. | Bank/employer circulars may need institution archives or case exhibits. A judgment's quotation is not a complete authenticated circular or amendment chain. |
| Ceylon Petroleum Corporation Act | 4 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/ceylon-petroleum-corporation-act/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Government Circulars | 4 | RESOLVE IDENTITY | [Example official circular source](https://pubad.gov.lk/web/index.php?lang=en&option=com_circular&view=circulars) | A generic family across issuers. Identify the exact ministry/department, number and date; availability cannot be certified for the family. |
| Industrial Disputes Act | 4 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/industrial-disputes-act/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Parliamentary Elections Act | 4 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/parliamentary-elections-act/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Provincial Councils Act | 4 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/provincial-councils-act/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Provincial Councils Elections Act | 4 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/provincial-councils-elections-act/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Referendum Act | 4 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/referendum-act/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Societies Registration Act | 4 | TEXT LOCATED — FOREIGN / RESOLVE | [India Code, 1860 Act](https://www.indiacode.nic.in/indiacode/handle/123456789/2262?view_type=browse) | Sample case passages concern Indian precedent. Resolve jurisdiction and applicable state amendments; do not import as a Sri Lankan principal Act. |
| State Industrial Corporations Act | 4 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/state-industrial-corporations-act/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Tribunals and Inquiries Act | 4 | TEXT LOCATED — FOREIGN | [UK 1958 original](https://www.legislation.gov.uk/ukpga/Eliz2/6-7/66/enacted); [UK 1992 versions](https://www.legislation.gov.uk/ukpga/1992/53/contents) | The cases discuss both UK Acts. Store them separately and use the UK version history with any unapplied-change warnings. |
| Associated Newspapers of Ceylon special provisions legislation | 3 | TEXT LOCATED | [Principal Law compilation](https://lankalaw.net/wp-content/uploads/2025/02/1981Y14V377C-1.html); [1974 amendment](https://lankalaw.net/wp-content/uploads/2025/02/1974Y0V0C23A.html) | Resolve as the Special Provisions Law, No. 28 of 1973, where supported. Retain conflicting Act/year spellings from OCR as evidence. |
| Brothels Ordinance | 3 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/brothels-ordinance/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Criminal Procedure Act (short title unresolved) | 3 | RESOLVE IDENTITY | [Possible 1979 Act source](https://www.srilankalaw.lk/code-of-criminal-procedure-act/) | Local case SLLR-1983-V2-009 gives No. 15 of 1979 despite a damaged title. Review all occurrences before creating a separate instrument. |
| Electricity Act | 3 | PARTIAL / RESOLVE | [Official PUCSL Acts collection](https://www.pucsl.gov.lk/legal_documents_types/acts/) | The collection lists different Electricity Acts and amendments. Match the case's number/year; do not substitute a recent replacement for an older Act. |
| Fauna and Flora Protection Ordinance | 3 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/fauna-and-flora-protection-ordinance/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Forest Ordinance | 3 | TEXT LOCATED / RESOLVE | [Forest Conservation Ordinance text](https://www.srilankalaw.lk/forest-conservation-ordinance/); [Ministry's historical identification](https://env.gov.lk/web/index.php/ta/department-of-forest-conservation) | An updated title is found. Verify the title-change amendment and obtain the version applicable to the case. |
| Gaming Ordinance | 3 | TEXT LOCATED | [Revised-edition scan](https://lankalaw.net/wp-content/uploads/2024/03/g59109.pdf) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Immigrants and Emigrants Act | 3 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/immigrants-and-emigrants-act/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Land Reform Law | 3 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/land-reform-law/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Antiquities Ordinance | 2 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/antiquities-ordinance/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Contagious Diseases Ordinance | 2 | TEXT LOCATED | [Public PDF copy](https://www.vertic.org/media/National%20Legislation/Sri%20Lanka/LK_Contagious_Disease_Ordinance.pdf) | Identify edition and amendment cutoff; a copied historical compilation does not establish the whole chain. |
| Excise Ordinance | 2 | TEXT LOCATED | [Revised-edition scan](https://lankalaw.net/wp-content/uploads/2024/03/e64123.pdf) | Also collect relevant excise notifications/orders separately when a case cites them. |
| Interpretation (Amendment) Act | 2 | TEXT LOCATED | [Act No. 18 of 1972](https://lankalaw.net/wp-content/uploads/2025/02/1972Y0V0C18A.html); [Further amendment in 1974](https://lankalaw.net/wp-content/uploads/2025/02/1974Y0V0C29A.html) | Link this amending instrument to the Interpretation Ordinance. Do not present it as a separate principal-law version. |
| Land Development Ordinance | 2 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/land-development-ordinance/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Lepers Ordinance | 2 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/lepers-ordinance/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Motor Traffic Act | 2 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/motor-traffic-act/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Newspapers Ordinance | 2 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/newspapers-ordinance/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Oaths Ordinance | 2 | TEXT LOCATED | [Oaths and Affirmations scan](https://lankalaw.net/wp-content/uploads/2024/03/oaa23257.pdf) | The displayed heading is Oaths and Affirmations, while section 1 supplies Oaths Ordinance as the short title. Preserve both. |
| Preventive Detention Act | 2 | PARTIAL — FOREIGN / RESOLVE | [India Code 1951 amending Act](https://www.indiacode.nic.in/repealedfileopen?rfilename=A1951-4.pdf); [1952 amendment](https://www.indiacode.nic.in/repealedfileopen?rfilename=A1952-34.pdf) | The sampled passage concerns India's 1950 Act. Amendments were located; the original and complete historical chain were not established. |
| Prison Rules | 2 | PARTIAL | [Official 2022 amending Gazette](https://documents.gov.lk/view/extra-gazettes/2022/7/2288-15_E.pdf) | An actual amending instrument is public. It is not the complete rules or a valid baseline for older case dates. |
| School Admission Circulars | 2 | NOT LOCATED FOR CASE DATE | [Example modern Ministry circular PDF](https://moe.gov.lk/wp-content/uploads/2025/09/13-2025-En.pdf) | The cases name Circular 2001/15. A modern publication is not a substitute: that exact original and its changes were not located in this check. |
| State Agricultural Corporations Act | 2 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/state-agricultural-corporations-act/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| State Lands (Recovery of Possession) Act | 2 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/state-lands-recovery-of-possession-act/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| State Lands Ordinance | 2 | PARTIAL / RESOLVE | [Government land-law handbook](https://mediation.gov.lk/documents/80/Handbook_on_Key_Legal_and_Adminstrative_Aspects_Relating_to_Land_and_Property__Ymv9n7R.pdf); [Crown Lands text candidate](https://www.srilankalaw.lk/crown-lands-ordinance/) | A government guide identifies this law. Verify its relationship to the Crown Lands title and the relevant revised edition; a handbook is not the original statute. |
| Trade Unions Ordinance | 2 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/trade-unions-ordinance/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Urban Councils Ordinance | 2 | TEXT LOCATED | [Parliament-hosted text](https://www.parliament.lk/files/ca/18.%20Urban%20Councils%20Ordinance.pdf); [2017 amendment](https://www.documents.gov.lk/view/acts/2017/10/21-2017_E.pdf) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Urban Development Authority Law | 2 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/urban-development-authority-law/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Bail Act | 1 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/bail-act/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Circular No. 1389 (identify issuer from context) | 1 | NOT LOCATED AS STANDALONE | [Weligodapola judgment discussing it](https://www.slcat.org/wp-content/uploads/2021/08/007-SLLR-SLLR-1989-V-2-WELIGODAPOLA-v.-SECRETARY-MINISTRY-OF-WOMENS-AFFAIRS-AND-TEACHING-HOSPITA.pdf) | Janapriya identifies the Health Ministry circular of 20 September 1979. Judicial excerpts exist, but the standalone circular and a full revision chain were not established. |
| Citizenship Act | 1 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/citizenship-act/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Departmental Circulars | 1 | RESOLVE IDENTITY | Exact source not established from the generic inventory title. | Identify the department, circular number and year from the judgment before searching its public archive. |
| Employees Provident Fund Act | 1 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/employees-provident-fund-act/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Explosives Act | 1 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/explosives-act/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Local Authorities Elections Ordinance | 1 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/local-authorities-elections-ordinance/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Mines and Minerals Act | 1 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/mines-and-minerals-act/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Monetary Law | 1 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/monetary-law-act/) | Resolve the exact enactment and historical edition; audit amendments, later replacement/repeal and savings instead of treating a current compilation as the case-date text. |
| Pradeshiya Sabha Act | 1 | TEXT LOCATED | [Public Act compilation](https://www.citizenslanka.org/wp-content/uploads/2016/02/Pradeshiya-Sabhas-Act-No-15-of-1987-E.pdf) | Section 1 permits commencement on appointed dates for all or some provisions. Obtain the relevant orders and subsequent amendments. |
| Presidential Elections Act | 1 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/presidential-elections-act/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| SJGH Board Act | 1 | TEXT LOCATED | [Act No. 54 of 1983 text](https://lankalaw.net/wp-content/uploads/2025/02/1983Y0V0C54A.html); [Parliament-hosted copy](https://www.parliament.lk/uploads/acts/gbills/english/3182.pdf) | A source for the Janapriya statute exists. Independently verify the amendment sequence and edition; keep Circular 1389 as a separate document. |
| Turnover Tax Act | 1 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/turnover-tax-act/) | Resolve the exact enactment and historical edition; audit amendments, later replacement/repeal and savings instead of treating a current compilation as the case-date text. |
| Vagrants Ordinance | 1 | TEXT LOCATED | [Secondary text page](https://www.srilankalaw.lk/vagrants-ordinance/) | Original text, all later amendments and effective-date orders still need a provision-level audit. |
| Wages Boards Ordinance | 1 | TEXT LOCATED | [Department of Labour PDF](https://www.labourdept.gov.lk/downloads/labour_code/17.pdf); [Wages Board Gazette collection](https://labourdept.gov.lk/extraordinary-gazettes-the-wages-boards-ordinance/) | A labour-code compilation and wage notifications are available. Track trade-specific decisions, dates and amendments separately. |

## Historical-chain findings that affect this project

### 1. Originals, revised editions and later consolidations must remain separate

For older Ordinances, a readily available document is often a revised-edition chapter containing changes accumulated over decades. For example, the [Penal Code scan](https://lankalaw.net/wp-content/uploads/2024/03/pc25130.pdf) lists historical amending enactments. Those references are useful discovery evidence, but the scan is not the original enactment and does not establish every intermediate version.

Proposed approach: label each representation as original, amending instrument, revised edition or consolidated snapshot; record its verified incorporation cutoff, or leave that cutoff unresolved. Reconstruct only intervals supported by the collected evidence. Preserve the user's existing snapshot-based approach without presenting summaries or newer wording as exact earlier law.

### 2. Enactment, certification, publication and commencement may differ

Two located sources demonstrate why these dates must not be collapsed:

- The [Human Rights Commission Act](https://www.hrcsl.lk/wp-content/uploads/2020/01/HRC-Act.pdf) provides for commencement by a ministerial Gazette order. The Act PDF alone therefore does not supply the appointed date.
- The [Supreme Court rules compilation](https://supremecourt.lk/wp-content/uploads/2025/09/SUPREME-COURT-RULES-COMPILED-BY-BASL-.pdf) reproduces a notification appointing **27 April 1992** for Parts I–IV of the **1990 Rules**. The title year is not the operative date for those parts.

A version resolver must retain section-specific commencement, retrospective effects, savings and transitional conditions. Where the necessary order is missing, it should report that uncertainty.

### 3. Emergency regulations need more than an amendment list

The [1993 Regulations](https://www.refworld.org/legal/decreees/natlegbod/1993/38870) identify Gazette No. 771/16 and the Public Security Ordinance as the enabling law. Each relevant set requires its own identity and text. Depending on its terms, the chain must also account for the applicable proclamation, amendments, rescission, expiry and any geographical or subject-matter limits.

The inventory's 64-case count combines references to different regulations. It cannot be represented by one timeless “Emergency Regulations” row.

### 4. Administrative codes and circulars have separate version histories

The [official Establishments Code description](https://pubad.gov.lk/web/index.php?id=20&lang=en&limitstart=2&option=com_content&view=category) distinguishes volumes and editions and explains amendment through Public Administration circulars. Collect the relevant edition plus each dated circular changing it. Do not apply a recent updated Volume I retrospectively to an early employment dispute.

The [Treasury Financial Regulations PDF](https://treasury.gov.lk/si/api/file/88bd6063-fe94-40b7-aa3d-d83196eb7f92) describes the 1992 revision, subsequent changes and a Gazette commencement mechanism. These require separate evidence.

Bank staff circulars are not automatically Public Administration circulars. For the detected Staff Circular 323/2001 and School Admission Circular 2001/15, the original issuer/document must be established before reconstructing changes.

### 5. Some inventory labels are duplicates, historical aliases or foreign references

Evidence in [other_law_mentions.csv](../../dataset/fundamental_rights/other_laws/other_law_mentions.csv) shows:

- “Criminal Procedure Act” can be a damaged/shortened reference to No. 15 of 1979; do not automatically create another principal enactment.
- “Criminal Procedure Code” can refer to an older Sri Lankan Code, shorthand for a later Act or comparative foreign law.
- The sampled **Societies Registration Act** and **Preventive Detention Act** passages discuss Indian precedent. **Tribunals and Inquiries Act** passages discuss UK legislation.
- “Companies Act”, “Finance Act” and “Electricity Act” need number, year and jurisdiction to distinguish different enactments.
- Treaty references must remain separate from domestic implementing Acts with similar names.

The existing inventory should therefore be treated as a discovery queue, not a ready-made import manifest.

### 6. Historical availability must be tracked per provision and period

Before returning a section as applicable on an incident date, the future importer/resolver should be able to show:

1. The resolved instrument and jurisdiction, original wording or an explicitly labelled starting snapshot, and source page/file evidence.
2. Every relevant amendment operation affecting that provision, with its authoritative text.
3. The effective date for each operation, distinguishing it from certification or publication.
4. Repeal/replacement, savings, transitional provisions and any conditions that make a date-only answer insufficient.
5. A version interval and confidence/verification status, or an explicit historical coverage gap.

A list of amendment numbers helps locate missing documents. It is not replacement wording. If a summary is used for research display, append it as a labelled note and keep strict applicability unresolved, consistent with the existing Constitution design.

## Recommended collection order after approval to implement

1. **First substantive batch:** Code of Criminal Procedure Act, Penal Code, Public Security Ordinance and Police Ordinance. They recur frequently in the FR selection and have located text sources. Complete an instrument-specific source audit before claiming historical coverage.
2. **Next:** Supreme Court Rules, Establishments Code and the exact Public Administration circulars cited in the cases. Prioritize dates and editions actually needed by the research cases.
3. **Targeted subsidiary-law batch:** the exact emergency regulations and Prison Rules cited by number/Gazette/date. Preserve gaps where earlier material remains missing.
4. **Case-driven additions:** Universities Act, National Environmental Act, Human Rights Commission Act, SJGH Board Act, and other identified Acts/Ordinances in the table.
5. **Hold for identification/source recovery:** generic government/departmental/staff circulars, School Admission Circular 2001/15 and standalone Circular 1389.
6. **Separate jurisdiction collection:** foreign statutes and international instruments. Link them to cases as references without classifying them automatically as applicable Sri Lankan law.

This order is a project recommendation based on the existing case counts and source findings. It does not declare that every document in a batch is already available or its chain complete.

## Decision supported by this report

Proceeding with a staged extension is reasonable. A claim that **all 87 groups have complete publicly available histories is not supported**. The next implementation should retain per-source access status, per-instrument missing-document lists and per-provision temporal coverage, while allowing users to inspect the supporting case passages.

The deliverable for this step is this report only.

