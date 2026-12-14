# FR laws: amendments and public availability

Assessment and cutoff: **14 December 2026**.

[Open the PDF report](FR_Laws_Amendments_Public_Availability_2026-12-14.pdf).

The report covers all **89 title categories** in the refreshed inventory of
**813 FR case texts**. It records located historical amendment identifiers,
principal/successor distinctions, public sources, document-access results and
remaining gaps. It does not certify a complete historical chain for every law.
No legislation was imported into the database.

## Verified results

- The live Government Printer catalogue returned **1,742 records**, dated
  1980–2026, with the latest returned record dated 3 December 2026.
- **349 official records** matched titles, historical amendment schedules or
  linked successor laws. The matches include omnibus and consequential-change
  leads whose exact parent relationships still need verification.
- **249 English PDFs** were downloaded and parsed.
- **96 additional records** had a verified Sinhala or Tamil PDF.
- **4 records** had no attached document in the checked catalogue: 61/1981,
  17/1982, 39/1982 and 60/1993. This does not establish that no copy exists elsewhere.
- **861 distinct number/year references** were identified across the statutory
  dossiers. These include principals, amendments, historical predecessors and
  successors; they are not 861 verified amending Acts.

The 345/349 downloadable-document result applies only to these matched official
records. It is **not** a completeness percentage for all amendments. Older laws,
unresolved identities, indirect amendments and circular/rule families have
unknown or incompletely checked denominators.

## Files

- [Category matrix](fr_law_category_availability_2026-12-14.csv): all 89 categories,
  identified histories, findings, gaps and source URLs.
- [Official document ledger](fr_law_document_availability_2026-12-14.csv): the
  349 matched records, language availability, download links and verified hashes.
- [Evidence JSON](FR_Laws_Amendments_Public_Availability_2026-12-14.json): the
  report's structured inputs, source outcomes and inventory fingerprint.
- [PDF renderer](build_fr_availability_pdf.py): regenerates the PDF from that JSON
  using ReportLab. Run `python docs/legislation/build_fr_availability_pdf.py`.

## Examples of findings

- The National Environmental chain includes amendment **15/2026**, beyond the
  older 1988 and 2000 amendments. [Ministry-hosted 2026 Act](https://www.env.gov.lk/web/images/2026/NENVACTs/NATIONAL_ENVIRONMENTAL_AMENDMENT_ACT_ENGLISH.pdf).
- IRD lists separate histories for the **2006** and **2017** Inland Revenue Acts,
  including amendment **11/2026**. Its displayed consolidation of the 2017 Act
  only incorporates amendments through 31 March 2025. [IRD Acts](https://www.ird.gov.lk/en/publications/sitepages/acts.aspx?menuid=1601).
- Companies amendment **12/2025** has an appointed commencement date of
  **30 March 2026** for its operative provisions. [Gazette 2480/47](https://documents.gov.lk/api/content-file-proxy?file=%2Fextra-gazette-content%2F2480-47_E_1784568049.pdf).
- The located 2026 Protection of the State from Terrorism document is a **Bill**;
  it is not counted as an enacted amendment or repeal. [Ministry of Justice document](https://www.moj.gov.lk/images/Gazette/Ministry/09-29/Terrorism_act-Eng.pdf).

The PDF includes source-specific access limitations, historical-edition caveats,
foreign/treaty distinctions and the information needed before building dated
legislation chains. The 3,558 unresolved references in the extraction review CSV
were not individually audited as additional categories.
