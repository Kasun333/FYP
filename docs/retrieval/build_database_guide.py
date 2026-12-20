"""Build the proposal-based retrieval database guide; does not modify any database."""
from pathlib import Path
from html import escape
import re

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, PageBreak,
    Preformatted, Flowable,
)

HERE = Path(__file__).resolve().parent
PDF = HERE / 'Legal_Lense_Retrieval_Database_Guide.pdf'
MD = HERE / 'Legal_Lense_Retrieval_Database_Guide.md'
for name, file in [('Arial', 'arial.ttf'), ('Arial-Bold', 'arialbd.ttf'),
                   ('Arial-Italic', 'ariali.ttf'), ('Consolas', 'consola.ttf')]:
    pdfmetrics.registerFont(TTFont(name, str(Path('C:/Windows/Fonts') / file)))
pdfmetrics.registerFontFamily('Arial', normal='Arial', bold='Arial-Bold', italic='Arial-Italic')
NAVY = colors.HexColor('#153047')
TEAL = colors.HexColor('#087F8C')
INK = colors.HexColor('#263747')
MUTED = colors.HexColor('#596B7A')
PALE = colors.HexColor('#EDF5F7')
LINE = colors.HexColor('#D9E2E8')
WIDTH = A4[0] - 96
styles = {
    'body': ParagraphStyle('body', fontName='Arial', fontSize=10, leading=14.3,
                           textColor=INK, spaceAfter=8),
    'small': ParagraphStyle('small', fontName='Arial', fontSize=8.5, leading=11.7,
                            textColor=MUTED, spaceAfter=7),
    'h1': ParagraphStyle('h1', fontName='Arial-Bold', fontSize=22, leading=27,
                         textColor=NAVY, spaceAfter=16),
    'h2': ParagraphStyle('h2', fontName='Arial-Bold', fontSize=12, leading=16,
                         textColor=TEAL, spaceBefore=6, spaceAfter=7),
    'cell': ParagraphStyle('cell', fontName='Arial', fontSize=8.6, leading=11.8,
                           textColor=INK),
    'th': ParagraphStyle('th', fontName='Arial-Bold', fontSize=8.8, leading=11.8,
                         textColor=colors.white),
    'code': ParagraphStyle('code', fontName='Consolas', fontSize=8.1, leading=10.8,
                           textColor=NAVY, backColor=PALE, borderPadding=10,
                           spaceBefore=5, spaceAfter=10),
}
story, markdown = [], []
page_no = 0

def p(text, style='body'):
    story.append(Paragraph(text, styles[style]))
    markdown.append(re.sub(r'<[^>]+>', '', text) + '\n')

def h(text):
    story.append(Paragraph(text, styles['h2']))
    markdown.append('### ' + text + '\n')

def page(title, subtitle=None):
    global page_no
    if page_no:
        story.append(PageBreak())
    page_no += 1
    p(f'{page_no:02d}  /  LEGAL LENSE · DATABASE DESIGN', 'small')
    story.append(Paragraph(title, styles['h1']))
    markdown.append('## ' + title + '\n')
    if subtitle:
        p(subtitle, 'small')

def table(headers, rows, widths):
    data = [[Paragraph(escape(x), styles['th']) for x in headers]]
    data += [[Paragraph(x, styles['cell']) for x in row] for row in rows]
    t = Table(data, colWidths=[WIDTH * x for x in widths], hAlign='LEFT', repeatRows=1)
    t.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), NAVY),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F3F7F9')]),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('LEFTPADDING', (0, 0), (-1, -1), 8),
        ('RIGHTPADDING', (0, 0), (-1, -1), 8),
        ('TOPPADDING', (0, 0), (-1, -1), 7),
        ('BOTTOMPADDING', (0, 0), (-1, -1), 7),
        ('LINEBELOW', (0, -1), (-1, -1), .5, LINE),
    ]))
    story.extend([t, Spacer(1, 10)])
    markdown.append('| ' + ' | '.join(headers) + ' |')
    markdown.append('| ' + ' | '.join(['---'] * len(headers)) + ' |')
    for row in rows:
        markdown.append('| ' + ' | '.join(re.sub('<[^>]+>', '', x) for x in row) + ' |')
    markdown.append('')

def note(title, text):
    t = Table([[Paragraph('<b>' + title + '</b><br/>' + text, styles['body'])]], colWidths=[WIDTH])
    t.setStyle(TableStyle([('BACKGROUND', (0,0),(-1,-1),PALE),
                          ('BOX',(0,0),(-1,-1),.6,LINE),
                          ('LEFTPADDING',(0,0),(-1,-1),12),
                          ('RIGHTPADDING',(0,0),(-1,-1),12),
                          ('TOPPADDING',(0,0),(-1,-1),10),
                          ('BOTTOMPADDING',(0,0),(-1,-1),4)]))
    story.extend([t, Spacer(1, 10)])
    markdown.append('> ' + title + ': ' + re.sub('<[^>]+>', '', text) + '\n')

def code(text):
    story.append(Preformatted(text, styles['code']))
    markdown.extend(['```', text, '```\n'])

class Architecture(Flowable):
    def __init__(self):
        Flowable.__init__(self)
        self.width, self.height = WIDTH, 350

    def draw(self):
        c = self.canv
        def box(x, y, w, height, title, sub, dark=False):
            c.setFillColor(NAVY if dark else PALE)
            c.setStrokeColor(LINE)
            c.roundRect(x,y,w,height,7,fill=1,stroke=1)
            c.setFillColor(colors.white if dark else NAVY)
            c.setFont('Arial-Bold',10)
            c.drawCentredString(x+w/2,y+height-19,title)
            c.setFont('Arial',8.5)
            c.drawCentredString(x+w/2,y+13,sub)
        def arrow(x1,y1,x2,y2):
            c.setStrokeColor(TEAL)
            c.setLineWidth(1.3)
            c.line(x1,y1,x2,y2)
            c.line(x2,y2,x2-3,y2+5)
            c.line(x2,y2,x2+3,y2+5)
        w=WIDTH
        box(0,292,w,54,'Query facts','Same text preparation as the stored case facts',True)
        box(0,207,w*.47,55,'BM25 lexical search','Case facts + token statistics')
        box(w*.53,207,w*.47,55,'BGE-M3 dense search','Query vector + stored fact vectors')
        arrow(w*.235,292,w*.235,262)
        arrow(w*.765,292,w*.765,262)
        arrow(w*.235,207,w*.235,180)
        arrow(w*.765,207,w*.765,180)
        box(0,128,w,52,'RRF: retain 200 unique case IDs','Fuse case ranks; keep the contributing scores and passages',True)
        arrow(w/2,128,w/2,104)
        box(0,49,w,55,'Rerank within that candidate pool','Legal-BERT / cross-encoder / graph / citations')
        arrow(w/2,49,w/2,26)
        c.setFont('Arial-Bold',10)
        c.setFillColor(TEAL)
        c.drawCentredString(w/2,10,'Ranking D → issue ranking E + authority ranking F → final top K')


page('A database design for\nyour retrieval methodology',
     'Prepared 13 December 2026 · Based on Legal Lense Proposal.pdf and the current FYP workspace')
p('<b>Recommendation:</b> keep <b>PostgreSQL</b> as the main database, add <b>pgvector</b> for stored embeddings, and run <b>BM25 locally in the Python retrieval service</b> for the initial research prototype. Keep the knowledge graph connected through the same case IDs. This fits your current 754-case corpus and the proposal’s target of approximately 2,000 judgments.')
note('The database does not run the whole methodology',
     'BGE-M3 and Legal-BERT are models that create representations or scores. BM25 is a lexical ranking algorithm. PostgreSQL stores the records; vector and lexical indexes make different kinds of search possible; application code combines the results.')
table(['Need', 'Recommended place'],[
    ['Facts, issues, laws, parties, dates and provenance', 'Existing PostgreSQL database <b>fr_research</b>, schema <b>fr</b>.'],
    ['BGE-M3 and Legal-BERT vectors', 'New retrieval tables in the same database, using pgvector. Keep model families and checkpoints separate. [1, 2, 3]'],
    ['BM25 search', 'A local <b>rank_bm25</b> index built from versioned facts text. It needs tokens and corpus statistics, not BGE vectors. [5]'],
    ['Graph and citation evidence', 'Case-linked graph records and resolved citation edges; a separate graph service is optional.'],
    ['Final rankings and explanations', 'Query/run records containing individual signal scores, model versions and supporting evidence.'],
], [.40,.60])
h('What this guide provides')
p('The following pages map your proposal to the database, explain what to embed, show how to produce 200 <i>cases</i>, distinguish two Legal-BERT uses, compare software options, and give a practical implementation and evaluation sequence.')
p('This is an architecture recommendation. No embedding models, search services or database migrations were installed or executed to prepare this guide.', 'small')

page('What your proposal requires')
p('The detailed methodology names <b>BGE-M3</b>, not an unspecified BGE checkpoint. References below use the PDF viewer’s page number; the printed page number is one lower.')
table(['Proposal location', 'Requirement', 'Database consequence'],[
    ['§3.3.8; PDF p.43', 'Separate BGE-M3 and Legal-BERT facts representations.', 'Store independent vectors with model identity, source hash and common case_id.'],
    ['§3.4.1; PDF pp.44–45', 'Relational, vector and graph components, hosted locally.', 'These are logical roles; they do not require three separate database servers.'],
    ['§§3.4.3–3.4.4; PDF pp.47–48', 'BM25 + BGE-M3, then RRF and top 200.', 'Maintain a lexical representation as well as vectors; fuse at case level.'],
    ['§§3.4.6–3.4.10; PDF pp.49–52', 'Legal-BERT, cross-encoder, citations and graph comparison.', 'Precompute reusable vectors; retain passage text for query-dependent scoring.'],
    ['§§3.4.11–3.4.15; PDF pp.52–55', 'Issue ranking E, authority ranking F and explanations.', 'Store issue vectors, structured authority, and provenance for supporting evidence.'],
    ['§3.5.2; PDF pp.56–57', 'Retain signals only if evaluation supports them.', 'Record each signal separately and version every experiment.'],
], [.25,.35,.40])
h('Your starting point, checked directly')
p('The local PostgreSQL server reports <b>18.7</b>. Database <b>fr_research</b> contains <b>754 judgments, 10,577 fact rows, 1,934 legal-issue rows and 3,842 citation rows</b>. These are extracted records, not validated relevance labels. The only installed extension is plpgsql; pgvector is neither installed nor listed as available on this server.')
p('Your schema already supplies the source records and hashes. It does not yet supply embedding tables, a BM25 retrieval layer, per-fact source spans, or resolved case-to-case citation IDs. The proposal’s roughly 2,000 cases are a target; 754 are currently imported.')
note('Treat model gains as hypotheses', 'MLM adaptation may improve familiarity with Sri Lankan legal text. It does not by itself prove better similarity ranking. The proposal’s evaluation-gated approach should decide whether adapted Legal-BERT improves the pipeline.')

page('How the pieces work together')
story.append(Architecture())
markdown.append('Query facts → parallel BM25 and BGE-M3 → case-level RRF → top 200 → Legal-BERT / cross-encoder / graph / citation → D → E and F → final top K.\n')
h('Offline: build once, then refresh when sources change')
p('Read ordered facts and metadata from PostgreSQL. Create reproducible section text and chunks. Generate BGE-M3 fact vectors, Legal-BERT fact vectors and individual issue vectors. Build the BM25 corpus from the same facts snapshot. Create graph and citation representations using case_id as the join key.')
h('Online: compute only what depends on the query')
p('Prepare the query facts, run the two initial searches, and fuse their case rankings. Load the 200 candidates’ stored Legal-BERT vectors, chunks and other evidence. Compute the query-specific scores, create the intermediate shortlist, and apply issue and authority ranking. Return cases with traceable supporting passages.')
note('One shared identifier', 'Every search hit must resolve to <b>case_id</b>. A chunk has its own chunk_id plus case_id. An index row number or a graph-local entity ID must never become the only identifier connecting a result to its judgment.')

page('How to structure the database')
p('Keep the existing <b>fr</b> tables. Add a separate schema such as <b>retrieval</b> for derived representations and experiments. The table names below are proposed, not tables that already exist.')
table(['Proposed record', 'Key fields and purpose'],[
    ['model_version', 'model_version_id; model name; exact checkpoint/revision; tokenizer; dimension; pooling; normalization; maximum tokens; training and code versions.'],
    ['index_snapshot', 'snapshot_id; corpus manifest/hash; ordered case-ID map; text recipe; BM25 variant, tokenizer, k1 and b; embedding model versions; build state.'],
    ['case_text', 'snapshot_id + case_id + section; canonical text; source extraction SHA-256; text SHA-256. Start with section=facts.'],
    ['text_chunk', 'snapshot_id + chunk_id; case_id; section; ordinal; text; offsets into canonical text; source fact/issue ordinals; token counts by tokenizer.'],
    ['bge_fact_vector', 'snapshot_id + case_id + model_version_id; vector(1024); input hash; aggregation recipe. Optional separate BGE chunk vectors. [1]'],
    ['legal_fact_vector / legal_chunk_vector', 'Snapshot, case/chunk ID and model version; vector(768) for the selected Legal-BERT base architecture; input hash. [3]'],
    ['legal_issue_vector', 'Snapshot, case_id, issue ordinal and model version; vector(768); issue text hash. Keep each issue separate from its holding.'],
    ['retrieval_run / candidate_score', 'run_id; snapshot and query hash; case_id; BM25/BGE ranks and scores; RRF; Legal-BERT; cross-encoder; graph; citation; issue; authority; final rank.'],
    ['evidence_link / citation_edge', 'Source case; chunk or extracted-item ID; source span if known; evidence type. Citation edges additionally need a resolved target case_id, treatment and resolution status.'],
], [.29,.71])
p('Enforce uniqueness at the stated keys. Store missing scores as <b>NULL plus a reason</b>, rather than treating “unavailable” as zero similarity. Add explicit links between graph-local IDs and case_id. Do not infer a citation edge from a name match alone.', 'small')
note('Preserve what can actually be traced', 'Current fr.fact rows have text and ordinal, but no original page spans. Keep the JSON item/ordinal as provenance now; add verified PDF/text spans when available. Never manufacture page numbers for an explanation.')

page('What should be embedded?')
table(['Representation', 'Input and storage rule'],[
    ['BGE-M3 facts', 'Join facts in ordinal order into a factual narrative. Store a 1024-dimensional dense vector. The published model supports up to 8,192 input tokens; count with its tokenizer. [1]'],
    ['Legal-BERT facts', 'Use the same factual content, with BERT-specific chunks. For nlpaueb/legal-bert-base-uncased, hidden size is 768 and the position limit is 512 tokens. [3]'],
    ['Legal-BERT issues', 'Embed each issue question independently. Keep its paired holding available as evidence, but do not silently append the answer to the issue embedding.'],
    ['Authority and laws', 'Retain exact court, judge, provision and date fields. The proposal also discusses embeddings for these sections; add separate versions if tested, while using structured fields for exact matching.'],
], [.27,.73])
h('Text preparation is part of the model specification')
p('Build facts_text by joining <b>fr.fact.fact ORDER BY ordinal</b>. Preserve negation, dates and distinctions such as “the petitioner alleged” versus a court finding. Avoid embedding the entire JSON serialization: keys and formatting are not the factual narrative. Do not silently mix outcomes, laws and holdings into the first-stage facts representation.')
h('Chunk long inputs without losing the final paragraphs')
p('The current facts narratives range from 111 to 47,129 characters; character length is not token length. Prefer sentence/paragraph boundaries, split oversized paragraphs, and retain offsets. For Legal-BERT, a starting chunk budget is roughly 400–450 content tokens, within the actual tokenizer limit including special tokens. This is a design starting point, not a measured optimum.')
p('For the baseline, retain chunk vectors and build one case vector by documented pooling. A possible rule is token-weighted averaging of chunk vectors followed by L2 normalization, with overlap not counted twice. Compare this against passage-based scoring on validation data: averaging can dilute a crucial fact, and cosine normalization does not eliminate that problem.')
note('Separate vector spaces', 'Compare BGE query vectors only with the same BGE checkpoint’s document vectors. Compare Legal-BERT query vectors only with matching Legal-BERT representations. Equal dimensions would not make different models’ coordinates compatible. BGE-M3’s learned sparse output is also not a substitute for your specified BM25 baseline.')

page('How to obtain the top 200 cases')
p('<b>1. Prepare the query facts.</b> Use the corpus text recipe. Apply any explicit eligibility restriction consistently to both search branches, and exclude the source case in held-out case-as-query experiments.')
p('<b>2. Run BM25 over case facts.</b> For the first prototype, use one lexical document per case. BM25 uses term frequencies, document frequencies and document lengths; it does not need neural embeddings. With rank_bm25, your application supplies the tokenization for both documents and queries. [5] Preserve useful legal references and negation when designing that tokenizer.')
p('<b>3. Run BGE-M3 similarity search.</b> Encode the query using the stored model version. Compare it with the case fact vectors using cosine similarity. Begin with exact search at this corpus size; approximate indexing can be tested later. [2]')
p('<b>4. Retrieve a deeper list from each branch.</b> A practical experiment starts at 300 unique cases per branch, or all eligible cases if fewer exist. Test 200/300/500 on validation data. If you use chunk search, aggregate scores by case_id before ranking cases; top 200 chunks may represent far fewer than 200 cases.')
h('Fuse ranks, then truncate once')
code('RRF(case) = sum(1 / (k + rank_r(case)))\n            over retrieval lists containing that case\n\nExample starting configuration: k = 60\nCandidate pool = top 200 unique case_ids by RRF')
p('Ranks start at 1. A missing case contributes zero from that list. RRF avoids directly adding incomparable raw BM25 and cosine scores. The constant 60 is a starting configuration to record and validate, not a required value in your proposal. Break ties deterministically, for example by case_id. [7]')
table(['Illustrative case', 'BM25 rank', 'BGE rank', 'RRF, k=60'],[
    ['A', '1', '10', '0.03068'], ['B', '5', '2', '0.03151'],
    ['C', 'Absent', '1', '0.01639'],
], [.34,.20,.20,.26])
p('These invented ranks illustrate the arithmetic: B ranks above A because it performs well in both lists. If fewer than 200 eligible cases exist, return that smaller set. Retain each branch’s original scores and ranks for later analysis.', 'small')
note('Candidate recall sets a ceiling', 'A relevant case excluded here cannot be recovered by reranking only these 200 cases. Measure Recall@200 before spending effort on later filters.')

page('What Legal-BERT does after retrieval')
table(['Stage', 'Computed offline', 'Computed for each query'],[
    ['Legal-BERT embedding similarity', 'Candidate facts/chunks encoded and pooled; issue vectors stored separately.', 'Encode query facts; compare against vectors for the 200 candidate IDs.'],
    ['Legal-BERT cross-encoder', 'Train or select a relevance-scoring checkpoint; retain candidate passage text.', 'Jointly encode query + candidate passage and produce a pair-dependent relevance score. [4]'],
    ['Graph / citation evidence', 'Fact graph and resolved directed citation edges.', 'Compare query/candidate structures and citation neighbourhoods within the defined pipeline.'],
    ['Issue and authority signals', 'Issue vectors and structured metadata.', 'Generate candidate query issues from Ranking D; compare issues; compute metadata features.'],
], [.26,.36,.38])
h('Pretrained Legal-BERT is not a ready-made relevance scorer')
p('The named Legal-BERT base checkpoint is an English legal-language pretraining model. Its token representations require an explicit pooling recipe for use as case embeddings. Continued masked-language training is different from retrieval-specific training. A cross-encoder additionally needs a relevance head and suitable training/evaluation; a newly initialized classification head does not supply meaningful relevance. [3, 4]')
p('Store the exact adapted checkpoint and pooling version. Use judged relevant/non-relevant query–case pairs for retrieval training when available. Test English and Sinhala/Tamil inputs separately: BGE-M3’s multilingual capability does not establish equivalent coverage for an English Legal-BERT stage. [1, 3]')
h('Rerank before discarding cases')
p('Fetch vectors with <b>case_id IN candidate_ids</b>. Exact comparison over 200 stored vectors is a simple baseline; a second corpus-wide nearest-neighbour search is unnecessary. For the cross-encoder, query + passage + special tokens must fit the 512-token budget. Score a bounded number of selected passages per case, save their IDs, and document how passage scores become a case score.')
p('Combine factual, cross-encoder, citation and graph signals into Ranking D; then apply the proposal’s issue ranking E and lower-weight authority ranking F. Validate any shortlist size, score normalization, fusion weights or learned ranker. Keep missing graph evidence distinct from evidence of a poor match.')
note('Scores are not explanations', 'A high cosine or cross-encoder score indicates a model’s ranking preference. Explain the match using actual factual passages, identified issues and supported graph relationships. Shared court or judge alone is weak evidence of substantive relevance.')

page('A concrete example from your dataset')
p('<b>Stored case:</b> SLLR-2019-X-sc-fr-198-2011-2701161c<br/><b>Extracted identifier:</b> S.C. (F/R) Application No: 198/2011')
p('The extracted JSON describes disputed arrest dates, alleged assaults, detention without production before a Magistrate, and medical records. Its issues include unlawful arrest, detention and Article 11 treatment. This example uses the extraction to illustrate retrieval; it is not a new verification of the underlying judgment.')
note('Example research query', '“A person says police arrested him without giving a reason, kept him for several days without taking him before a magistrate, and assaulted him in custody. Find similar cases.”')
table(['Step', 'What is read or calculated'],[
    ['Lexical branch', 'BM25 searches the case facts for terms such as arrest, custody, assault and Magistrate. The strength depends on tokenization and corpus statistics.'],
    ['Dense branch', 'BGE-M3 compares the query’s meaning with the stored facts vector; different wording may still be semantically similar.'],
    ['Candidate selection', 'RRF merges case rankings. This case proceeds only if it is among the resulting 200 unique IDs.'],
    ['Detailed comparison', 'Load its Legal-BERT facts vector and relevant chunks. Score query–passage pairs and obtain available graph/citation features.'],
    ['Issue comparison', 'Compare generated candidate query issues with separately stored issue questions. Do not treat generated issues as confirmed legal conclusions.'],
    ['Result evidence', 'Return the case ID, factual/issue overlap, relevant differences, and supporting source locations where verified.'],
], [.26,.74])
h('The record to retain for a search result')
code('run_id + snapshot_id + case_id\nbm25_score, bm25_rank, bge_score, bge_rank, rrf_score\nlegalbert_score, crossencoder_score, graph_score\ncitation_score, issue_score, authority_score, final_rank\nmatched_chunk_ids, issue_ordinals, evidence_links\nmodel_versions, missing_signal_reasons')
p('No scores or ranks have been measured for this example. Retrieval has not been implemented or benchmarked by this report. In the current data, the two named citations are text records; citation-neighbourhood scoring requires resolving them to stable target IDs first.', 'small')

page('Which software should you use?')
table(['Option', 'Fit for this project', 'Trade-off'],[
    ['PostgreSQL + pgvector + Python BM25<br/><b>Recommended now</b>', 'Retain your relational store; add vector columns; build BM25 locally from case facts. [2, 5]', 'Few services and easy SQL joins. Application must manage BM25 rebuilds and version consistency.'],
    ['PostgreSQL + pgvector + OpenSearch BM25', 'Useful when a persistent search service, richer text analysis or concurrent search warrants it. OpenSearch uses BM25 by default. [6]', 'Adds a service and a second indexed copy of text. Synchronize updates through stable IDs and snapshots.'],
    ['PostgreSQL + local Qdrant', 'Alternative vector service if independent vector storage and APIs are preferred. [8]', 'Requires synchronization with PostgreSQL. Explicitly select/configure the BM25 path; do not assume any sparse score equals your chosen baseline.'],
    ['PostgreSQL + local NumPy or FAISS + BM25', 'Practical experiment path if pgvector installation delays progress. FAISS is a vector-search library. [9]', 'Maintain vector-file hashes and the row-to-case-ID map. Library indexes are not the relational source of truth.'],
], [.31,.36,.33])
h('Why PostgreSQL alone is not enough as currently configured')
p('Your installed database stores text and metadata but has no vector extension. pgvector adds vector storage and distance search. PostgreSQL’s built-in <b>ts_rank / ts_rank_cd</b> full-text ranking is not the BM25 algorithm specified in the proposal; installing pgvector does not add BM25. Use an explicit BM25 implementation. [2, 10]')
h('Windows deployment choice')
p('To use pgvector with the current Windows server, install a compatible build for PostgreSQL 18 and the machine architecture, then enable it in fr_research. The official project documents Windows build steps and a container option. An extension cannot be enabled before its server files exist. [2] A container would be a separate deployment requiring a deliberate restore/migration, not a change made by this guide.')
note('Local deployment matches your proposal', 'Run databases, indexes, model inference and backups on the intended local infrastructure. A cloud-managed vector database is not necessary for the methodology. A dedicated graph database can be introduced when graph query requirements justify it; it is not a prerequisite for BGE + BM25.')

page('An illustrative SQL design')
p('This small sketch shows the links for the BGE facts branch. It is <b>not a production migration</b> and has not been run. A complete implementation also needs the model/snapshot records, chunks, Legal-BERT tables and run/evidence records described earlier.')
code('CREATE EXTENSION IF NOT EXISTS vector;\nCREATE SCHEMA retrieval;\n\nCREATE TABLE retrieval.fact_document (\n  snapshot_id text NOT NULL,\n  case_id text NOT NULL REFERENCES fr.judgment(case_id),\n  source_sha256 text NOT NULL,\n  text_sha256 text NOT NULL,\n  facts_text text NOT NULL,\n  PRIMARY KEY (snapshot_id, case_id)\n);\n\nCREATE TABLE retrieval.bge_fact_vector (\n  snapshot_id text NOT NULL,\n  case_id text NOT NULL,\n  model_version_id text NOT NULL,\n  embedding vector(1024) NOT NULL,\n  PRIMARY KEY (snapshot_id, case_id, model_version_id),\n  FOREIGN KEY (snapshot_id, case_id)\n    REFERENCES retrieval.fact_document(snapshot_id, case_id)\n);\n\n-- Application binds :query_vector from the same model.\n-- No approximate index is needed for this baseline.\nSELECT case_id,\n       1 - (embedding <=> :query_vector) AS cosine_score\nFROM retrieval.bge_fact_vector\nWHERE snapshot_id = :snapshot\n  AND model_version_id = :model_version\nORDER BY embedding <=> :query_vector, case_id\nLIMIT 300;')
p('The colon-prefixed values are explanatory placeholders; bind them with the database driver’s actual parameter syntax. pgvector’s &lt;=&gt; operator computes cosine distance, so 1 minus that distance yields cosine similarity. [2] The 300-result list is an input to RRF, not the final top 200.')
h('Add Legal-BERT without mixing representations')
p('Use a separate vector(768) table for Legal-BERT fact vectors and another keyed by issue ordinal for legal issues. Constrain model IDs to a registry whose dimension and input recipe match each table. In the complete schema, enforce snapshot/model foreign keys and valid source hashes.')
note('Account for your existing importer', 'manage.py currently replaces changed cases by deleting and reinserting their judgment row. Adding restrictive foreign keys can block that operation; cascading them can erase derived rows. Before implementation, adopt revision-preserving upserts or an explicit invalidation/rebuild process. Leave immutable old snapshots usable until the replacement is complete.')

page('Build, refresh and evaluate')
h('A practical implementation order')
p('<b>1. Freeze a baseline snapshot.</b> Record all 754 case IDs and extraction hashes. Generate facts_text in ordinal order and record the normalization recipe. Keep originals unchanged.')
p('<b>2. Implement the first stage.</b> Install the selected vector storage, generate BGE-M3 vectors, build BM25, and implement case-level RRF. Validate the top-200 candidate set before adding more signals.')
p('<b>3. Add Legal-BERT and evidence.</b> Define pooling and chunk budgets, precompute facts/issue vectors, and evaluate the adapted encoder. Add a trained cross-encoder, resolved citations and graph features as separate experiments. Then test Ranking D, issue ranking E and authority ranking F.')
p('<b>4. Publish complete versions atomically.</b> Build a new snapshot, check IDs, dimensions, hashes and representation coverage, then switch the active snapshot pointer. Each query pins one snapshot. Keep the previous one for rollback. Rebuild affected embeddings when text/model recipes change; refresh BM25 corpus statistics when the collection changes.')
h('What to measure before accepting each stage')
table(['Measure', 'Purpose'],[
    ['Recall@200', 'Share of judged relevant eligible cases retained for each query. Report judging coverage and any incomplete relevance pools.'],
    ['nDCG@10 / MRR / Precision@10', 'Quality near the top after reranking. Use the same held-out queries across BM25, BGE, RRF and each added signal.'],
    ['Latency and memory', 'Measure per-stage and end-to-end median/p95 on your actual machine; report CPU/GPU and batch/passage limits.'],
    ['Coverage and ablations', 'Count missing vectors, unresolved citations and unsupported evidence. Test each added signal independently and in combination.'],
], [.31,.69])
p('Split by case and keep related/duplicate judgments together to limit leakage. Exclude the query case from candidates. For retrospective precedent search, restrict candidates and citation evidence to what existed at the chosen date. Keep held-out cases out of supervised training; document any use of unlabelled test-corpus text for MLM adaptation. Use citation-derived labels as weak supervision, not exhaustive ground truth.')
h('Storage is modest; inference needs benchmarking')
p('At 754 cases, one float32 BGE vector and one float32 Legal-BERT vector per case require about <b>5.15 MiB</b> of raw values: 754 × (1024 + 768) × 4 bytes. At 2,000 cases that is about 13.67 MiB. This excludes chunks, issue vectors, SQL/index overhead, model weights and runtime memory. It is a sizing calculation, not a hardware performance claim.')

page('Sources and reading map', 'Technical sources checked 13 December 2026. Recommendations and example settings are design judgments, not measured project results.')
h('Your proposal and repository')
p('<b>Primary:</b> Legal Lense Proposal.pdf, <i>A Data-Sovereign Legal Research Assistant for Explainable Precedent Retrieval in Sri Lanka</i>. Main sections used: §§3.3.7–3.3.8, 3.4.1–3.4.15 and 3.5.2–3.6; PDF pp.42–63. See page 2 of this guide for precise topic references.', 'small')
p('<b>Existing implementation:</b> databases/fr_extracted/schemas/fr/schema.sql, manage.py and README.md; extraction/schema.py; knowledge_graph/schema_V1.json and Vocabulary_V1.json. The example is dataset/fundamental_rights/extracted/SLLR-2019-X-sc-fr-198-2011-2701161c.json. Database counts and extension availability were obtained with read-only SQL.', 'small')
h('Official technical references')
refs = [
    ('1', 'BAAI — BGE-M3 model card', 'https://huggingface.co/BAAI/bge-m3', 'Dimensions, input limit, dense/sparse modes and multilingual model description.'),
    ('2', 'pgvector — official project documentation', 'https://github.com/pgvector/pgvector', 'Vector columns, cosine distance, exact/approximate search and Windows installation.'),
    ('3', 'NLP-AUEB — Legal-BERT model and configuration', 'https://huggingface.co/nlpaueb/legal-bert-base-uncased', 'Pretraining model and corpus description. Configuration linked below.'),
    ('4', 'Sentence Transformers — Cross-Encoders', 'https://sbert.net/examples/cross_encoder/applications/README.html', 'Independent embeddings versus joint query–document scoring.'),
    ('5', 'rank_bm25 — project documentation', 'https://github.com/dorianbrown/rank_bm25', 'Local BM25 algorithms and caller-provided preprocessing.'),
    ('6', 'OpenSearch — Keyword search', 'https://docs.opensearch.org/latest/search-plugins/keyword-search/', 'BM25 lexical scoring and its term/document-length inputs.'),
    ('7', 'OpenSearch — Reciprocal rank fusion', 'https://docs.opensearch.org/latest/vector-search/ai-search/hybrid-search/rrf/', 'Rank-based fusion formula and treatment of missing results.'),
    ('8', 'Qdrant — Overview', 'https://qdrant.tech/documentation/overview/', 'Vector-service alternative and local deployment entry points.'),
    ('9', 'FAISS — official project', 'https://github.com/facebookresearch/faiss', 'Vector similarity-search library alternative.'),
    ('10', 'PostgreSQL 18 — Controlling Text Search', 'https://www.postgresql.org/docs/18/textsearch-controls.html', 'Built-in text-search representation and ranking functions.'),
]
for num,title,url,desc in refs:
    p(f'<b>[{num}] <link href="{url}" color="#087F8C">{escape(title)}</link></b><br/>{escape(desc)}', 'small')
    markdown.append(f'[{num}] [{title}]({url})\n')
p('<b>Legal-BERT dimensions:</b> <link href="https://huggingface.co/nlpaueb/legal-bert-base-uncased/raw/main/config.json" color="#087F8C">official config.json</link> specifies hidden_size=768 and max_position_embeddings=512.', 'small')
markdown.append('Legal-BERT config: https://huggingface.co/nlpaueb/legal-bert-base-uncased/raw/main/config.json\n')

def decorate(canvas, doc):
    canvas.saveState()
    canvas.setStrokeColor(LINE)
    canvas.line(48, 43, A4[0]-48, 43)
    canvas.setFont('Arial', 8)
    canvas.setFillColor(MUTED)
    canvas.drawString(48, 29, 'LEGAL LENSE  |  Retrieval database architecture  |  13 December 2026')
    canvas.drawRightString(A4[0]-48, 29, str(doc.page))
    canvas.restoreState()

doc = SimpleDocTemplate(str(PDF), pagesize=A4, rightMargin=48, leftMargin=48,
                        topMargin=42, bottomMargin=57,
                        title='Legal Lense — Retrieval Database Design',
                        author='Legal Lense project — architecture guide',
                        subject='BGE-M3, BM25, Legal-BERT and evidence storage, based on the project proposal')
doc.build(story, onFirstPage=decorate, onLaterPages=decorate)
MD.write_text('# Legal Lense — Retrieval Database Design\n\n' + '\n'.join(markdown), encoding='utf-8')
print(PDF)
print(MD)
