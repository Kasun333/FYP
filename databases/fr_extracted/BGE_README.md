# Offline BGE-M3 facts embeddings

This pipeline embeds **only the ordered `facts` of the extracted FR cases**. It does not
embed authority, laws, issues, holdings, or full judgment text. It does not run BM25,
Legal-BERT, or online retrieval.

The source is `dataset/fundamental_rights/extracted/*.json`, checked against every
stored row in `fr_research.fr` using the existing importer before processing. Model
inference runs locally on CPU with external model access disabled. Downloading the
public model is a separate preparation step and sends no case content.

## Representation

- Model: `BAAI/bge-m3`, pinned revision `5617a9f61b028005a4858fdac845db406aefb181`.
- Dense output: 1,024 float32 values. The published pooling configuration selects the
  final CLS representation, which is L2-normalized here.
- Text: original fact strings joined in ordinal order by a newline, with no change
  to names, allegations, negation, dates, or other wording.
- Chunks: up to **512 total model tokens**, including special tokens. Prefer fact or
  sentence boundaries, split oversized spans when necessary, and retain exact
  Unicode character offsets and source fact ordinals. Chunks do not overlap and
  concatenate back to the entire facts text. Tokenizer truncation is disabled.
- Case vector: token-count-weighted mean of its normalized chunk vectors, followed
  by L2 normalization. A single-chunk case uses that representation after normalization.
- The 512-token setting is a CPU/memory choice; BGE-M3 itself supports longer inputs.
  This combined case vector is **not** a direct full-narrative model pass. The recipe
  must also be used when constructing comparable query case vectors in future work.

Every snapshot records source extraction and text hashes, model asset checksums,
the checkpoint, pooling/chunk recipe, inference settings, code hash, and package
versions. Chunk and case vector checksums cover little-endian float32 bytes.
These checks establish processing integrity, not legal relevance or retrieval quality.

## Local installation

The isolated environment is `databases/fr_extracted/.venv-embeddings`. It and all
model/download files are Git-ignored; models are under `legislation/.local/models`.

```powershell
python -m venv databases/fr_extracted/.venv-embeddings
.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe -m pip install torch==2.15.0+cpu --index-url https://download.pytorch.org/whl/cpu
.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe -m pip install -r databases/fr_extracted/requirements-embeddings.txt
python databases/fr_extracted/prepare_bge.py
```

The downloader verifies model files against SHA-256 LFS hashes or Git blob hashes
from the pinned publisher revision, and records a local download manifest. Large
files use four resumable byte-range downloads; partial artifacts can be retained
until the assembled file has passed the publisher's checksum check.

The local PostgreSQL 18 server needs pgvector installed and enabled. On this machine,
pgvector 0.8.7 was installed into the workspace PostgreSQL distribution from the
community-built PostgreSQL 18 Windows package below, after inspecting its public
build workflow. It builds the upstream source with MSVC. This is a community binary,
not an official upstream pgvector binary distribution.

- Release: <https://github.com/nicoloboschi/pgvector_compiled/releases/tag/v0.18.346>
- File: `pgvector-x86_64-pc-windows-msvc-pg18.zip`
- GitHub asset SHA-256: `f4f670d7b800a46148be7b175ee9f687b04632800080d1006139d422a5df5469`
- Local installation receipt: `legislation/.local/pgvector-install.json`.
- Official source/build instructions: <https://github.com/pgvector/pgvector>.

Use a package compiled for the actual server major version and architecture. Installing
the Python `pgvector` package alone does not install the server extension. The `build`
command enables the extension and creates its version-checked retrieval schema.

## Build, resume, and verify

Run from the repository root:

```powershell
.\legislation\.venv\Scripts\python.exe legislation/scripts/local_postgres.py start
.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe databases/fr_extracted/embed_bge.py plan
.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe databases/fr_extracted/embed_bge.py build
.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe databases/fr_extracted/embed_bge.py status
.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe databases/fr_extracted/embed_bge.py verify
```

Defaults: CPU float32, four intra-op threads, one inter-op thread, one chunk at a
time. `build --limit 3` computes at most three missing cases for a trial. A partial
build remains `building` and is not activated. Running `build` again with unchanged
sources, model files, code and configuration verifies completed cases and resumes
missing ones. Failed inference cannot commit a partial case.

The final transaction rechecks all source rows, every chunk span/token count, vector
dimensions/finiteness/norms/checksums, and case aggregation. Only a complete build is
marked `ready` and assigned to `retrieval.active_embedding`. The verification report
is written to `databases/fr_extracted/bge_build_report.json` after successful validation.
The raw relational importer and schema remain unchanged.

## Database tables

| Table | Contents |
|---|---|
| `retrieval.embedding_model` | Pinned model and complete representation configuration |
| `retrieval.bge_build` | Immutable build identity, expected coverage, status, verification |
| `retrieval.bge_case` | One facts text and combined vector per case per build |
| `retrieval.bge_chunk` | Ordered fact spans, text, source ordinals, tokens and chunk vectors |
| `retrieval.active_embedding` | Pointer to the complete active BGE facts build |

`retrieval.active_bge_case` and `retrieval.active_bge_chunk` expose the active snapshot
only while its case coverage and extraction hashes match the current `fr.judgment`.
`retrieval.bge_build_health` reports coverage and source freshness. Inspection queries
are in [bge_queries.sql](schemas/retrieval/bge_queries.sql).

Derived snapshots retain `case_id` and source hashes without a foreign key to the
mutable `fr.judgment` row. This is deliberate: the source importer deletes and
reinserts changed judgments. Old embeddings must survive that operation for auditing,
but must not silently be reused against changed sources. If a case is added, removed,
or its extraction hash changes, the active views return no rows until a matching
build is generated and activated. This pipeline does not reuse old vectors across
different snapshot IDs; it resumes within one snapshot. Old builds are retained.

No approximate nearest-neighbour index is created during this offline task. Primary
keys support case/chunk lookup; future exact vector search can operate on this corpus
without an ANN index. Full original judgments remain in the existing PDF/text files;
the new tables store the exact extracted facts narrative and its chunks.

## Validation and backup

```powershell
.\databases\fr_extracted\.venv-embeddings\Scripts\python.exe -m unittest discover -s databases/fr_extracted/tests -v
.\legislation\.venv\Scripts\python.exe databases/backup.py
```

The FR dump includes the retrieval schema and vectors. Restoring it requires the
server-side pgvector extension files on the destination server. Keep model artifacts
and the installation receipt locally as well; they are not embedded in the dump.
The repository's SQL and report are reproducible instructions, not a replacement for
backing up the database containing the vectors.

Model reference: <https://huggingface.co/BAAI/bge-m3>. The local dense implementation
uses the checkpoint's published CLS pooling and normalized outputs; sparse and
ColBERT heads are not used for this task.
