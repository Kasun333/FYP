# Case 009 · Source inventory

**Adiapathan v. Attorney-General & Another · S.C. Application No. 17/79 · 19 June 1979**

My reading of the [cleaned judgment](../../../dataset/fundamental_rights/text_clean/SLLR-1978-V1-009.txt) gives **21 core entities, 52 distinct propositions, 32 direct fact-to-fact relationships and no prior-case citations**. Including the seven named lawyers brings the entity count to **28**. The first 21 rows below form the core list.

This is a proposed reference for review. The judgment has no uniquely prescribed graph size. For example, counting receipt, return and request separately produces three facts where one compound record could cover the same information. These IDs are local to this inventory. They differ from the IDs assigned in each [model run](v16-nemotron-vs-q4-q6-SLLR-1978-V1-009.md).

| Counted item | Number | Counting rule |
|---|---:|---|
| Core entities | 21 | 3 parties, 3 judges, 3 institutions including the court, 1 constitution, 4 provisions, 4 places, 2 languages and 1 instrument type |
| Additional named counsel | 7 | 4 for the petitioner and 3 for the respondents. The text identifies the side without consistently naming the individual speaker. |
| Facts and propositions | 52 | 10 background, 4 procedural, 8 on issues left open, 9 on submissions and rules, 8 on constitutional reasoning, 7 on payment and remedy, 6 on outcome and concurrence |
| Directed relationships | 32 | 8 PRECEDES, 4 OPPOSED_BY and 20 SUPPORTS. Participant roles and links implied only by chains are excluded. |
| Other judgments cited | 0 | The caption identifies the current case. The four numbered constitutional provisions belong to the entity inventory. |

## How to use the counts

- The earlier audit checked **10 selected entities, 12 fact topics and 7 key relationships**. Those were checklists. A 100% score on them does not establish exhaustive extraction.
- Match by meaning, speaker, polarity and evidence. A compound fact may cover several rows. A repeated claim earns credit once. Dividing raw model counts by the totals here would give misleading recall.
- I followed the project’s [fact labels](../../../pipeline/graph_extraction/prompts/final_json_labels_v5.txt) and relationship rules archived at `fa8fbd8` in `pipeline/graph_extraction/prompts/relationship_rules_v6.txt`. An attributed argument records what a party said. It carries no implication that the court accepted it.
- I counted the cheque as a type. The first cheque and later dispatch remain distinct events. I treated amounts, dates, docket numbers, payment methods, correspondence, affidavit and application details as attributes or facts. Generic officials, hypothetical sale items and unnamed authorities do not get separate nodes. The court, dates, appearance list and opinion author are captured as metadata or entity roles, without separate facts for the listing itself.
- The line numbers below refer to the cleaned text. Counsel spellings preserve that text, including possible OCR errors. Verify them against the scan before using the names as canonical IDs. This inventory is a manual reading of the supplied source, without independent annotation.

## Entity inventory

| ID | Group | Entity or role | Lines |
|---|---|---|---|
| E1 | Parties | Adiapathan, the petitioner | 4–6, 12, 25 |
| E2 | Parties | Attorney-General, first named respondent and adviser | 6, 30 |
| E3 | Parties | Superintendent of the Employees’ Provident Fund, second respondent | 12, 25, 30 |
| E4 | Bench | Samerawickrame J., author of the reasons | 8, 15, 24 |
| E5 | Bench | Thamotheram J., concurring | 8, 48 |
| E6 | Bench | Ismail J., concurring | 8, 49 |
| E7 | Court and institutions | Supreme Court of Sri Lanka | 1, 7 |
| E8 | Court and institutions | Central Bank | 25 |
| E9 | Court and institutions | Employees’ Provident Fund (EPF) | 25, 27 |
| E10 | Law | Constitution of Sri Lanka (1978) | 11–12, 29 |
| E11 | Law | Article 126 | 12, 29, 44 |
| E12 | Law | Article 22(1), called section 22(1) in the text | 37 |
| E13 | Law | Article 22(2)(a) | 34–35, 42 |
| E14 | Law | Article 22(2)(c) | 34 |
| E15 | Place | Sri Lanka | 37 |
| E16 | Place | Colombo, a hypothetical example | 37 |
| E17 | Place | Northern Province | 37 |
| E18 | Place | Eastern Province | 37 |
| E19 | Language | Sinhala | 25, 30 |
| E20 | Language | Tamil | 25, 30, 37 |
| E21 | Instrument | Cheque as an instrument type | 25, 30, 42 |
| E22 | Petitioner’s counsel | V.S.A. Putlenayagam | 20 |
| E23 | Petitioner’s counsel | S.C,Chandrahasan | 20 |
| E24 | Petitioner’s counsel | G. Kumaratingam | 20 |
| E25 | Petitioner’s counsel | Mrs. S. Gnartakaran | 20 |
| E26 | Respondents’ counsel | K.M.M.B. Kutatunga | 21 |
| E27 | Respondents’ counsel | D. Premar atne | 21 |
| E28 | Respondents’ counsel | C. Sithamparapiffai | 21 |

## Distinct propositions

The headnote and opinion often state the same holding. For instance, lines 47 and 50 give one dismissal, F48. The opposing submissions and the court’s conclusion in F24, F30 and F33 have different speakers. The endorsement hypothetical and absence of supporting evidence in F38 and F39 also need separate treatment.

| ID | Group | Proposition | Lines |
|---|---|---|---|
| F1 | Background | The petitioner was entitled to Rs. 5,585.77 in EPF benefits. | 25 |
| F2 | Background | On or about 6 November 1978 he received a Sinhala cheque for that sum. | 25 |
| F3 | Background | He said he could neither read nor understand Sinhala. | 25 |
| F4 | Background | He returned the cheque. | 25 |
| F5 | Background | He requested a cheque drawn in Tamil from the Superintendent. | 25 |
| F6 | Background | He sent several reminders. | 25 |
| F7 | Background | Around March 1979 he received a communication from the Superintendent. | 26–27 |
| F8 | Background | The communication said the payment procedure was under consideration and payment would follow the decision. | 27 |
| F9 | Background | The Superintendent offered interim payment by official-language cheque and asked whether the petitioner wanted it immediately. | 27 |
| F10 | Background | The petitioner said he refused an official-language cheque. | 27 |
| F11 | Proceedings | On or about 20 April 1979 the petitioner filed an Article 126 application. | 28–29 |
| F12 | Proceedings | He sought an order directing the Superintendent to issue a Tamil cheque for the amount due. | 12, 29 |
| F13 | Proceedings | The Superintendent filed an affidavit describing steps taken to obtain directions. | 30 |
| F14 | Proceedings | According to the affidavit, on the Attorney-General’s advice the Superintendent sent a Sinhala cheque with a Tamil translation after the application was filed. | 30 |
| F15 | Issues left open | There was discussion about the language of an envelope containing a communication. | 33 |
| F16 | Issues left open | The petitioner had not raised the envelope issue in his petition. | 33 |
| F17 | Issues left open | The court therefore did not decide the envelope issue. | 33 |
| F18 | Issues left open | The petition initially invoked Article 22(2)(a) and (c). | 34 |
| F19 | Issues left open | Counsel for the petitioner did not pursue Article 22(2)(c). | 34 |
| F20 | Issues left open | Article 22(2)(c) addresses obtaining an officially executed document or a translation in either national language. | 34 |
| F21 | Issues left open | The court left open whether drawing a cheque constitutes execution of a document. | 34 |
| F22 | Issues left open | If so, the court also left open whether the cheque itself must be obtainable in the chosen national language. | 34 |
| F23 | Submissions and rules | Article 22(2)(a) addresses receiving communications from, communicating with and transacting business with officials in either national language. | 35 |
| F24 | Submissions and rules | Petitioner’s counsel argued the cheque was part of the official communication. | 12, 35 |
| F25 | Submissions and rules | Petitioner’s counsel separately argued that the communication and business rights entitled him to a Tamil cheque in any event. | 12, 35 |
| F26 | Submissions and rules | Respondent’s counsel cited the general rule in section 22(1) on the official language of administration. | 36–37 |
| F27 | Submissions and rules | Respondent’s counsel stressed the proviso for Tamil administration for certain purposes in the Northern and Eastern provinces. | 37 |
| F28 | Submissions and rules | Respondent’s counsel said a cheque drawn in Colombo would ordinarily use the official language. | 37 |
| F29 | Submissions and rules | Respondent’s counsel said a cheque drawn in the Northern and Eastern provinces might have been in Tamil. | 37 |
| F30 | Submissions and rules | Respondent’s counsel denied that the cheque was part of the communication. | 37–39 |
| F31 | Submissions and rules | Respondent’s counsel denied that the business limb entitled the petitioner to a Tamil cheque. | 37–39 |
| F32 | Constitutional reasoning | The court distinguished an addendum or appendix intended to be read as part of a writing. | 42 |
| F33 | Constitutional reasoning | The court held that this cheque was merely an enclosure, outside the communication. | 14, 42 |
| F34 | Constitutional reasoning | The court interpreted communication and business as negotiations, discussions, offers and acceptances. | 42 |
| F35 | Constitutional reasoning | In the court’s sale example the provision would not apply to the item purchased. | 42 |
| F36 | Constitutional reasoning | The court compared receiving a cheque to receiving currency. | 42 |
| F37 | Constitutional reasoning | Article 22(2)(a) did not entitle the petitioner to a cheque in a specified national language. | 42 |
| F38 | Constitutional reasoning | The result might have differed if endorsement in the official language had been required. | 43 |
| F39 | Constitutional reasoning | The court found no evidence of that endorsement requirement. | 43 |
| F40 | Payment and remedy | The court considered a right to a cheque in the preferred language possible under ordinary law. | 16, 44 |
| F41 | Payment and remedy | Legal tender is the ordinary method of payment unless a legal provision or express or implied agreement provides for cheque payment. | 16, 44 |
| F42 | Payment and remedy | In the absence of such a provision or agreement the petitioner could insist on legal tender and cheque payment would require agreement. | 16, 44 |
| F43 | Payment and remedy | If the petitioner wanted a Tamil cheque, the Superintendent would have to provide one or pay in legal tender. | 16, 44 |
| F44 | Payment and remedy | Any such language entitlement would arise under civil law rather than the Constitution. | 16, 44 |
| F45 | Payment and remedy | Article 126 provides a remedy only for denial of constitutionally granted fundamental or language rights. | 14, 44 |
| F46 | Payment and remedy | The petitioner could not obtain Article 126 relief for denial of that possible civil-law right. | 14, 44 |
| F47 | Outcome and concurrence | The particular complaint could not be sustained. | 47 |
| F48 | Outcome and concurrence | The application failed and was dismissed. | 47, 50 |
| F49 | Outcome and concurrence | The court recognized a sense of grievance over the way payment was communicated. | 47 |
| F50 | Outcome and concurrence | The court made no order for costs against the petitioner. | 47 |
| F51 | Outcome and concurrence | Thamotheram J. agreed. | 48 |
| F52 | Outcome and concurrence | Ismail J. agreed. | 49 |

## Directed fact relationships

Read each row from source to target. The line references cover both endpoints. The list records direct links I could justify from the text. It excludes speculative causal connections and avoids generating every possible pair in chronological order. The concurrences stand as facts. No separate reasons are given for them.

| ID | Source | Relationship | Target | Basis | Lines |
|---|---|---|---|---|---|
| R1 | F2 | PRECEDES | F4 | Receipt came before the cheque was returned. | 25 |
| R2 | F4 | PRECEDES | F6 | Reminders followed return of the cheque. | 25 |
| R3 | F5 | PRECEDES | F6 | Reminders followed the Tamil-cheque request. | 25 |
| R4 | F6 | PRECEDES | F7 | The account places the reminders before the March communication. | 25 and 26–27 |
| R5 | F9 | PRECEDES | F10 | The petitioner responded to the interim offer. | 27 |
| R6 | F7 | PRECEDES | F11 | The March communication preceded the April filing. | 26–27 and 28–29 |
| R7 | F11 | PRECEDES | F14 | The judgment expressly dates dispatch after filing. | 28–29 and 30 |
| R8 | F18 | PRECEDES | F19 | Initial reliance in the petition preceded counsel declining to pursue (c). | 34 |
| R9 | F24 | OPPOSED_BY | F30 | The respondent disputed the petitioner’s communication argument. | 12, 35 and 37–39 |
| R10 | F25 | OPPOSED_BY | F31 | The respondent disputed the claimed language entitlement. | 12, 35 and 37–39 |
| R11 | F24 | OPPOSED_BY | F33 | The enclosure finding rejected the petitioner’s first argument. | 12, 35 and 14, 42 |
| R12 | F25 | OPPOSED_BY | F37 | The language holding rejected the second argument. | 12, 35 and 42 |
| R13 | F16 | SUPPORTS | F17 | The envelope issue was outside the petition. | 33 |
| R14 | F19 | SUPPORTS | F21 | Non-reliance explains reservation of the execution issue. | 34 |
| R15 | F19 | SUPPORTS | F22 | The same reason explains reservation of the chosen-language issue. | 34 |
| R16 | F26 | SUPPORTS | F28 | The administrative rule grounds counsel’s Colombo example. | 36–37 and 37 |
| R17 | F27 | SUPPORTS | F29 | The regional proviso grounds counsel’s alternative example. | 37 |
| R18 | F32 | SUPPORTS | F33 | The addendum distinction explains the enclosure finding. | 42 and 14, 42 |
| R19 | F33 | SUPPORTS | F37 | Excluding the cheque from the communication defeats one basis for a language right. | 14, 42 and 42 |
| R20 | F33 | SUPPORTS | F46 | The headnote draws the link from enclosure to denial of relief. | 14, 42 and 14, 44 |
| R21 | F34 | SUPPORTS | F37 | The business limb concerns dealings rather than the instrument received. | 42 |
| R22 | F35 | SUPPORTS | F37 | The sale analogy illustrates the limit of the business limb. | 42 |
| R23 | F36 | SUPPORTS | F37 | The currency comparison supports the same limit. | 42 |
| R24 | F40 | SUPPORTS | F44 | The possible ordinary-law basis explains the conditional civil-law conclusion. | 16, 44 |
| R25 | F41 | SUPPORTS | F42 | The general payment rule explains the default in this case. | 16, 44 |
| R26 | F42 | SUPPORTS | F43 | The legal-tender default explains the payment alternative. | 16, 44 |
| R27 | F37 | SUPPORTS | F46 | The court found no relevant constitutional language entitlement. | 42 and 14, 44 |
| R28 | F44 | SUPPORTS | F46 | A possible civil-law entitlement would fall outside this remedy. | 16, 44 and 14, 44 |
| R29 | F45 | SUPPORTS | F46 | The Article 126 threshold limits the remedy. | 14, 44 |
| R30 | F46 | SUPPORTS | F48 | Unavailability of constitutional relief supports dismissal. | 14, 44 and 47, 50 |
| R31 | F47 | SUPPORTS | F48 | The specific complaint failed. | 47 and 47, 50 |
| R32 | F49 | SUPPORTS | F50 | The acknowledged grievance explains the costs decision. | 47 |
