# Legal Lense — Retrieval Database Design

01  /  LEGAL LENSE · DATABASE DESIGN

## A database design for
your retrieval methodology

Prepared 13 December 2026 · Based on Legal Lense Proposal.pdf and the current FYP workspace

Recommendation: keep PostgreSQL as the main database, add pgvector for stored embeddings, and run BM25 locally in the Python retrieval service for the initial research prototype. Keep the knowledge graph connected through the same case IDs. This fits your current 754-case corpus and the proposal’s target of approximately 2,000 judgments.

> The database does not run the whole methodology: BGE-M3 and Legal-BERT are models that create representations or scores. BM25 is a lexical ranking algorithm. PostgreSQL stores the records; vector and lexical indexes make different kinds of search possible; application code combines the results.

| Need | Recommended place |
| --- | --- |
| Facts, issues, laws, parties, dates and provenance | Existing PostgreSQL database fr_research, schema fr. |
| BGE-M3 and Legal-BERT vectors | New retrieval tables in the same database, using pgvector. Keep model families and checkpoints separate. [1, 2, 3] |
| BM25 search | A local rank_bm25 index built from versioned facts text. It needs tokens and corpus statistics, not BGE vectors. [5] |
| Graph and citation evidence | Case-linked graph records and resolved citation edges; a separate graph service is optional. |
| Final rankings and explanations | Query/run records containing individual signal scores, model versions and supporting evidence. |

### What this guide provides

The following pages map your proposal to the database, explain what to embed, show how to produce 200 cases, distinguish two Legal-BERT uses, compare software options, and give a practical implementation and evaluation sequence.

This is an architecture recommendation. No embedding models, search services or database migrations were installed or executed to prepare this guide.

02  /  LEGAL LENSE · DATABASE DESIGN

## What your proposal requires

The detailed methodology names BGE-M3, not an unspecified BGE checkpoint. References below use the PDF viewer’s page number; the printed page number is one lower.

| Proposal location | Requirement | Database consequence |
| --- | --- | --- |
| §3.3.8; PDF p.43 | Separate BGE-M3 and Legal-BERT facts representations. | Store independent vectors with model identity, source hash and common case_id. |
| §3.4.1; PDF pp.44–45 | Relational, vector and graph components, hosted locally. | These are logical roles; they do not require three separate database servers. |
| §§3.4.3–3.4.4; PDF pp.47–48 | BM25 + BGE-M3, then RRF and top 200. | Maintain a lexical representation as well as vectors; fuse at case level. |
| §§3.4.6–3.4.10; PDF pp.49–52 | Legal-BERT, cross-encoder, citations and graph comparison. | Precompute reusable vectors; retain passage text for query-dependent scoring. |
| §§3.4.11–3.4.15; PDF pp.52–55 | Issue ranking E, authority ranking F and explanations. | Store issue vectors, structured authority, and provenance for supporting evidence. |
| §3.5.2; PDF pp.56–57 | Retain signals only if evaluation supports them. | Record each signal separately and version every experiment. |

### Your starting point, checked directly

The local PostgreSQL server reports 18.7. Database fr_research contains 754 judgments, 10,577 fact rows, 1,934 legal-issue rows and 3,842 citation rows. These are extracted records, not validated relevance labels. The only installed extension is plpgsql; pgvector is neither installed nor listed as available on this server.

Your schema already supplies the source records and hashes. It does not yet supply embedding tables, a BM25 retrieval layer, per-fact source spans, or resolved case-to-case citation IDs. The proposal’s roughly 2,000 cases are a target; 754 are currently imported.

> Treat model gains as hypotheses: MLM adaptation may improve familiarity with Sri Lankan legal text. It does not by itself prove better similarity ranking. The proposal’s evaluation-gated approach should decide whether adapted Legal-BERT improves the pipeline.

03  /  LEGAL LENSE · DATABASE DESIGN

## How the pieces work together

Query facts → parallel BM25 and BGE-M3 → case-level RRF → top 200 → Legal-BERT / cross-encoder / graph / citation → D → E and F → final top K.

### Offline: build once, then refresh when sources change

Read ordered facts and metadata from PostgreSQL. Create reproducible section text and chunks. Generate BGE-M3 fact vectors, Legal-BERT fact vectors and individual issue vectors. Build the BM25 corpus from the same facts snapshot. Create graph and citation representations using case_id as the join key.

### Online: compute only what depends on the query

Prepare the query facts, run the two initial searches, and fuse their case rankings. Load the 200 candidates’ stored Legal-BERT vectors, chunks and other evidence. Compute the query-specific scores, create the intermediate shortlist, and apply issue and authority ranking. Return cases with traceable supporting passages.

> One shared identifier: Every search hit must resolve to case_id. A chunk has its own chunk_id plus case_id. An index row number or a graph-local entity ID must never become the only identifier connecting a result to its judgment.

04  /  LEGAL LENSE · DATABASE DESIGN

## How to structure the database

Keep the existing fr tables. Add a separate schema such as retrieval for derived representations and experiments. The table names below are proposed, not tables that already exist.

| Proposed record | Key fields and purpose |
| --- | --- |
| model_version | model_version_id; model name; exact checkpoint/revision; tokenizer; dimension; pooling; normalization; maximum tokens; training and code versions. |
| index_snapshot | snapshot_id; corpus manifest/hash; ordered case-ID map; text recipe; BM25 variant, tokenizer, k1 and b; embedding model versions; build state. |
| case_text | snapshot_id + case_id + section; canonical text; source extraction SHA-256; text SHA-256. Start with section=facts. |
| text_chunk | snapshot_id + chunk_id; case_id; section; ordinal; text; offsets into canonical text; source fact/issue ordinals; token counts by tokenizer. |
| bge_fact_vector | snapshot_id + case_id + model_version_id; vector(1024); input hash; aggregation recipe. Optional separate BGE chunk vectors. [1] |
| legal_fact_vector / legal_chunk_vector | Snapshot, case/chunk ID and model version; vector(768) for the selected Legal-BERT base architecture; input hash. [3] |
| legal_issue_vector | Snapshot, case_id, issue ordinal and model version; vector(768); issue text hash. Keep each issue separate from its holding. |
| retrieval_run / candidate_score | run_id; snapshot and query hash; case_id; BM25/BGE ranks and scores; RRF; Legal-BERT; cross-encoder; graph; citation; issue; authority; final rank. |
| evidence_link / citation_edge | Source case; chunk or extracted-item ID; source span if known; evidence type. Citation edges additionally need a resolved target case_id, treatment and resolution status. |

Enforce uniqueness at the stated keys. Store missing scores as NULL plus a reason, rather than treating “unavailable” as zero similarity. Add explicit links between graph-local IDs and case_id. Do not infer a citation edge from a name match alone.

> Preserve what can actually be traced: Current fr.fact rows have text and ordinal, but no original page spans. Keep the JSON item/ordinal as provenance now; add verified PDF/text spans when available. Never manufacture page numbers for an explanation.

05  /  LEGAL LENSE · DATABASE DESIGN

## What should be embedded?

| Representation | Input and storage rule |
| --- | --- |
| BGE-M3 facts | Join facts in ordinal order into a factual narrative. Store a 1024-dimensional dense vector. The published model supports up to 8,192 input tokens; count with its tokenizer. [1] |
| Legal-BERT facts | Use the same factual content, with BERT-specific chunks. For nlpaueb/legal-bert-base-uncased, hidden size is 768 and the position limit is 512 tokens. [3] |
| Legal-BERT issues | Embed each issue question independently. Keep its paired holding available as evidence, but do not silently append the answer to the issue embedding. |
| Authority and laws | Retain exact court, judge, provision and date fields. The proposal also discusses embeddings for these sections; add separate versions if tested, while using structured fields for exact matching. |

### Text preparation is part of the model specification

Build facts_text by joining fr.fact.fact ORDER BY ordinal. Preserve negation, dates and distinctions such as “the petitioner alleged” versus a court finding. Avoid embedding the entire JSON serialization: keys and formatting are not the factual narrative. Do not silently mix outcomes, laws and holdings into the first-stage facts representation.

### Chunk long inputs without losing the final paragraphs

The current facts narratives range from 111 to 47,129 characters; character length is not token length. Prefer sentence/paragraph boundaries, split oversized paragraphs, and retain offsets. For Legal-BERT, a starting chunk budget is roughly 400–450 content tokens, within the actual tokenizer limit including special tokens. This is a design starting point, not a measured optimum.

For the baseline, retain chunk vectors and build one case vector by documented pooling. A possible rule is token-weighted averaging of chunk vectors followed by L2 normalization, with overlap not counted twice. Compare this against passage-based scoring on validation data: averaging can dilute a crucial fact, and cosine normalization does not eliminate that problem.

> Separate vector spaces: Compare BGE query vectors only with the same BGE checkpoint’s document vectors. Compare Legal-BERT query vectors only with matching Legal-BERT representations. Equal dimensions would not make different models’ coordinates compatible. BGE-M3’s learned sparse output is also not a substitute for your specified BM25 baseline.

06  /  LEGAL LENSE · DATABASE DESIGN

## How to obtain the top 200 cases

1. Prepare the query facts. Use the corpus text recipe. Apply any explicit eligibility restriction consistently to both search branches, and exclude the source case in held-out case-as-query experiments.

2. Run BM25 over case facts. For the first prototype, use one lexical document per case. BM25 uses term frequencies, document frequencies and document lengths; it does not need neural embeddings. With rank_bm25, your application supplies the tokenization for both documents and queries. [5] Preserve useful legal references and negation when designing that tokenizer.

3. Run BGE-M3 similarity search. Encode the query using the stored model version. Compare it with the case fact vectors using cosine similarity. Begin with exact search at this corpus size; approximate indexing can be tested later. [2]

4. Retrieve a deeper list from each branch. A practical experiment starts at 300 unique cases per branch, or all eligible cases if fewer exist. Test 200/300/500 on validation data. If you use chunk search, aggregate scores by case_id before ranking cases; top 200 chunks may represent far fewer than 200 cases.

### Fuse ranks, then truncate once

```
RRF(case) = sum(1 / (k + rank_r(case)))
            over retrieval lists containing that case

Example starting configuration: k = 60
Candidate pool = top 200 unique case_ids by RRF
```

Ranks start at 1. A missing case contributes zero from that list. RRF avoids directly adding incomparable raw BM25 and cosine scores. The constant 60 is a starting configuration to record and validate, not a required value in your proposal. Break ties deterministically, for example by case_id. [7]

| Illustrative case | BM25 rank | BGE rank | RRF, k=60 |
| --- | --- | --- | --- |
| A | 1 | 10 | 0.03068 |
| B | 5 | 2 | 0.03151 |
| C | Absent | 1 | 0.01639 |

These invented ranks illustrate the arithmetic: B ranks above A because it performs well in both lists. If fewer than 200 eligible cases exist, return that smaller set. Retain each branch’s original scores and ranks for later analysis.

> Candidate recall sets a ceiling: A relevant case excluded here cannot be recovered by reranking only these 200 cases. Measure Recall@200 before spending effort on later filters.

07  /  LEGAL LENSE · DATABASE DESIGN

## What Legal-BERT does after retrieval

| Stage | Computed offline | Computed for each query |
| --- | --- | --- |
| Legal-BERT embedding similarity | Candidate facts/chunks encoded and pooled; issue vectors stored separately. | Encode query facts; compare against vectors for the 200 candidate IDs. |
| Legal-BERT cross-encoder | Train or select a relevance-scoring checkpoint; retain candidate passage text. | Jointly encode query + candidate passage and produce a pair-dependent relevance score. [4] |
| Graph / citation evidence | Fact graph and resolved directed citation edges. | Compare query/candidate structures and citation neighbourhoods within the defined pipeline. |
| Issue and authority signals | Issue vectors and structured metadata. | Generate candidate query issues from Ranking D; compare issues; compute metadata features. |

### Pretrained Legal-BERT is not a ready-made relevance scorer

The named Legal-BERT base checkpoint is an English legal-language pretraining model. Its token representations require an explicit pooling recipe for use as case embeddings. Continued masked-language training is different from retrieval-specific training. A cross-encoder additionally needs a relevance head and suitable training/evaluation; a newly initialized classification head does not supply meaningful relevance. [3, 4]

Store the exact adapted checkpoint and pooling version. Use judged relevant/non-relevant query–case pairs for retrieval training when available. Test English and Sinhala/Tamil inputs separately: BGE-M3’s multilingual capability does not establish equivalent coverage for an English Legal-BERT stage. [1, 3]

### Rerank before discarding cases

Fetch vectors with case_id IN candidate_ids. Exact comparison over 200 stored vectors is a simple baseline; a second corpus-wide nearest-neighbour search is unnecessary. For the cross-encoder, query + passage + special tokens must fit the 512-token budget. Score a bounded number of selected passages per case, save their IDs, and document how passage scores become a case score.

Combine factual, cross-encoder, citation and graph signals into Ranking D; then apply the proposal’s issue ranking E and lower-weight authority ranking F. Validate any shortlist size, score normalization, fusion weights or learned ranker. Keep missing graph evidence distinct from evidence of a poor match.

> Scores are not explanations: A high cosine or cross-encoder score indicates a model’s ranking preference. Explain the match using actual factual passages, identified issues and supported graph relationships. Shared court or judge alone is weak evidence of substantive relevance.

08  /  LEGAL LENSE · DATABASE DESIGN

## A concrete example from your dataset

Stored case: SLLR-2019-X-sc-fr-198-2011-2701161cExtracted identifier: S.C. (F/R) Application No: 198/2011

The extracted JSON describes disputed arrest dates, alleged assaults, detention without production before a Magistrate, and medical records. Its issues include unlawful arrest, detention and Article 11 treatment. This example uses the extraction to illustrate retrieval; it is not a new verification of the underlying judgment.

> Example research query: “A person says police arrested him without giving a reason, kept him for several days without taking him before a magistrate, and assaulted him in custody. Find similar cases.”

| Step | What is read or calculated |
| --- | --- |
| Lexical branch | BM25 searches the case facts for terms such as arrest, custody, assault and Magistrate. The strength depends on tokenization and corpus statistics. |
| Dense branch | BGE-M3 compares the query’s meaning with the stored facts vector; different wording may still be semantically similar. |
| Candidate selection | RRF merges case rankings. This case proceeds only if it is among the resulting 200 unique IDs. |
| Detailed comparison | Load its Legal-BERT facts vector and relevant chunks. Score query–passage pairs and obtain available graph/citation features. |
| Issue comparison | Compare generated candidate query issues with separately stored issue questions. Do not treat generated issues as confirmed legal conclusions. |
| Result evidence | Return the case ID, factual/issue overlap, relevant differences, and supporting source locations where verified. |

### The record to retain for a search result

```
run_id + snapshot_id + case_id
bm25_score, bm25_rank, bge_score, bge_rank, rrf_score
legalbert_score, crossencoder_score, graph_score
citation_score, issue_score, authority_score, final_rank
matched_chunk_ids, issue_ordinals, evidence_links
model_versions, missing_signal_reasons
```

No scores or ranks have been measured for this example. Retrieval has not been implemented or benchmarked by this report. In the current data, the two named citations are text records; citation-neighbourhood scoring requires resolving them to stable target IDs first.

09  /  LEGAL LENSE · DATABASE DESIGN

## Which software should you use?

| Option | Fit for this project | Trade-off |
| --- | --- | --- |
| PostgreSQL + pgvector + Python BM25Recommended now | Retain your relational store; add vector columns; build BM25 locally from case facts. [2, 5] | Few services and easy SQL joins. Application must manage BM25 rebuilds and version consistency. |
| PostgreSQL + pgvector + OpenSearch BM25 | Useful when a persistent search service, richer text analysis or concurrent search warrants it. OpenSearch uses BM25 by default. [6] | Adds a service and a second indexed copy of text. Synchronize updates through stable IDs and snapshots. |
| PostgreSQL + local Qdrant | Alternative vector service if independent vector storage and APIs are preferred. [8] | Requires synchronization with PostgreSQL. Explicitly select/configure the BM25 path; do not assume any sparse score equals your chosen baseline. |
| PostgreSQL + local NumPy or FAISS + BM25 | Practical experiment path if pgvector installation delays progress. FAISS is a vector-search library. [9] | Maintain vector-file hashes and the row-to-case-ID map. Library indexes are not the relational source of truth. |

### Why PostgreSQL alone is not enough as currently configured

Your installed database stores text and metadata but has no vector extension. pgvector adds vector storage and distance search. PostgreSQL’s built-in ts_rank / ts_rank_cd full-text ranking is not the BM25 algorithm specified in the proposal; installing pgvector does not add BM25. Use an explicit BM25 implementation. [2, 10]

### Windows deployment choice

To use pgvector with the current Windows server, install a compatible build for PostgreSQL 18 and the machine architecture, then enable it in fr_research. The official project documents Windows build steps and a container option. An extension cannot be enabled before its server files exist. [2] A container would be a separate deployment requiring a deliberate restore/migration, not a change made by this guide.

> Local deployment matches your proposal: Run databases, indexes, model inference and backups on the intended local infrastructure. A cloud-managed vector database is not necessary for the methodology. A dedicated graph database can be introduced when graph query requirements justify it; it is not a prerequisite for BGE + BM25.

10  /  LEGAL LENSE · DATABASE DESIGN

## An illustrative SQL design

This small sketch shows the links for the BGE facts branch. It is not a production migration and has not been run. A complete implementation also needs the model/snapshot records, chunks, Legal-BERT tables and run/evidence records described earlier.

```
CREATE EXTENSION IF NOT EXISTS vector;
CREATE SCHEMA retrieval;

CREATE TABLE retrieval.fact_document (
  snapshot_id text NOT NULL,
  case_id text NOT NULL REFERENCES fr.judgment(case_id),
  source_sha256 text NOT NULL,
  text_sha256 text NOT NULL,
  facts_text text NOT NULL,
  PRIMARY KEY (snapshot_id, case_id)
);

CREATE TABLE retrieval.bge_fact_vector (
  snapshot_id text NOT NULL,
  case_id text NOT NULL,
  model_version_id text NOT NULL,
  embedding vector(1024) NOT NULL,
  PRIMARY KEY (snapshot_id, case_id, model_version_id),
  FOREIGN KEY (snapshot_id, case_id)
    REFERENCES retrieval.fact_document(snapshot_id, case_id)
);

-- Application binds :query_vector from the same model.
-- No approximate index is needed for this baseline.
SELECT case_id,
       1 - (embedding <=> :query_vector) AS cosine_score
FROM retrieval.bge_fact_vector
WHERE snapshot_id = :snapshot
  AND model_version_id = :model_version
ORDER BY embedding <=> :query_vector, case_id
LIMIT 300;
```

The colon-prefixed values are explanatory placeholders; bind them with the database driver’s actual parameter syntax. pgvector’s &lt;=&gt; operator computes cosine distance, so 1 minus that distance yields cosine similarity. [2] The 300-result list is an input to RRF, not the final top 200.

### Add Legal-BERT without mixing representations

Use a separate vector(768) table for Legal-BERT fact vectors and another keyed by issue ordinal for legal issues. Constrain model IDs to a registry whose dimension and input recipe match each table. In the complete schema, enforce snapshot/model foreign keys and valid source hashes.

> Account for your existing importer: manage.py currently replaces changed cases by deleting and reinserting their judgment row. Adding restrictive foreign keys can block that operation; cascading them can erase derived rows. Before implementation, adopt revision-preserving upserts or an explicit invalidation/rebuild process. Leave immutable old snapshots usable until the replacement is complete.

11  /  LEGAL LENSE · DATABASE DESIGN

## Build, refresh and evaluate

### A practical implementation order

1. Freeze a baseline snapshot. Record all 754 case IDs and extraction hashes. Generate facts_text in ordinal order and record the normalization recipe. Keep originals unchanged.

2. Implement the first stage. Install the selected vector storage, generate BGE-M3 vectors, build BM25, and implement case-level RRF. Validate the top-200 candidate set before adding more signals.

3. Add Legal-BERT and evidence. Define pooling and chunk budgets, precompute facts/issue vectors, and evaluate the adapted encoder. Add a trained cross-encoder, resolved citations and graph features as separate experiments. Then test Ranking D, issue ranking E and authority ranking F.

4. Publish complete versions atomically. Build a new snapshot, check IDs, dimensions, hashes and representation coverage, then switch the active snapshot pointer. Each query pins one snapshot. Keep the previous one for rollback. Rebuild affected embeddings when text/model recipes change; refresh BM25 corpus statistics when the collection changes.

### What to measure before accepting each stage

| Measure | Purpose |
| --- | --- |
| Recall@200 | Share of judged relevant eligible cases retained for each query. Report judging coverage and any incomplete relevance pools. |
| nDCG@10 / MRR / Precision@10 | Quality near the top after reranking. Use the same held-out queries across BM25, BGE, RRF and each added signal. |
| Latency and memory | Measure per-stage and end-to-end median/p95 on your actual machine; report CPU/GPU and batch/passage limits. |
| Coverage and ablations | Count missing vectors, unresolved citations and unsupported evidence. Test each added signal independently and in combination. |

Split by case and keep related/duplicate judgments together to limit leakage. Exclude the query case from candidates. For retrospective precedent search, restrict candidates and citation evidence to what existed at the chosen date. Keep held-out cases out of supervised training; document any use of unlabelled test-corpus text for MLM adaptation. Use citation-derived labels as weak supervision, not exhaustive ground truth.

### Storage is modest; inference needs benchmarking

At 754 cases, one float32 BGE vector and one float32 Legal-BERT vector per case require about 5.15 MiB of raw values: 754 × (1024 + 768) × 4 bytes. At 2,000 cases that is about 13.67 MiB. This excludes chunks, issue vectors, SQL/index overhead, model weights and runtime memory. It is a sizing calculation, not a hardware performance claim.

12  /  LEGAL LENSE · DATABASE DESIGN

## Sources and reading map

Technical sources checked 13 December 2026. Recommendations and example settings are design judgments, not measured project results.

### Your proposal and repository

Primary: Legal Lense Proposal.pdf, A Data-Sovereign Legal Research Assistant for Explainable Precedent Retrieval in Sri Lanka. Main sections used: §§3.3.7–3.3.8, 3.4.1–3.4.15 and 3.5.2–3.6; PDF pp.42–63. See page 2 of this guide for precise topic references.

Existing implementation: databases/fr_extracted/schemas/fr/schema.sql, manage.py and README.md; extraction/schema.py; knowledge_graph/schema_V1.json and Vocabulary_V1.json. The example is dataset/fundamental_rights/extracted/SLLR-2019-X-sc-fr-198-2011-2701161c.json. Database counts and extension availability were obtained with read-only SQL.

### Official technical references

[1] BAAI — BGE-M3 model cardDimensions, input limit, dense/sparse modes and multilingual model description.

[1] [BAAI — BGE-M3 model card](https://huggingface.co/BAAI/bge-m3)

[2] pgvector — official project documentationVector columns, cosine distance, exact/approximate search and Windows installation.

[2] [pgvector — official project documentation](https://github.com/pgvector/pgvector)

[3] NLP-AUEB — Legal-BERT model and configurationPretraining model and corpus description. Configuration linked below.

[3] [NLP-AUEB — Legal-BERT model and configuration](https://huggingface.co/nlpaueb/legal-bert-base-uncased)

[4] Sentence Transformers — Cross-EncodersIndependent embeddings versus joint query–document scoring.

[4] [Sentence Transformers — Cross-Encoders](https://sbert.net/examples/cross_encoder/applications/README.html)

[5] rank_bm25 — project documentationLocal BM25 algorithms and caller-provided preprocessing.

[5] [rank_bm25 — project documentation](https://github.com/dorianbrown/rank_bm25)

[6] OpenSearch — Keyword searchBM25 lexical scoring and its term/document-length inputs.

[6] [OpenSearch — Keyword search](https://docs.opensearch.org/latest/search-plugins/keyword-search/)

[7] OpenSearch — Reciprocal rank fusionRank-based fusion formula and treatment of missing results.

[7] [OpenSearch — Reciprocal rank fusion](https://docs.opensearch.org/latest/vector-search/ai-search/hybrid-search/rrf/)

[8] Qdrant — OverviewVector-service alternative and local deployment entry points.

[8] [Qdrant — Overview](https://qdrant.tech/documentation/overview/)

[9] FAISS — official projectVector similarity-search library alternative.

[9] [FAISS — official project](https://github.com/facebookresearch/faiss)

[10] PostgreSQL 18 — Controlling Text SearchBuilt-in text-search representation and ranking functions.

[10] [PostgreSQL 18 — Controlling Text Search](https://www.postgresql.org/docs/18/textsearch-controls.html)

Legal-BERT dimensions: official config.json specifies hidden_size=768 and max_position_embeddings=512.

Legal-BERT config: https://huggingface.co/nlpaueb/legal-bert-base-uncased/raw/main/config.json
