"""Optional one-time upgrade on a PostgreSQL server with an approved pgvector installation."""
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
from databases.fr_extracted.embed_legalbert import common, ddl, schema, text_hash, vector_hash


def migrate(conn):
    with conn.transaction():
        if not conn.execute('SELECT pg_try_advisory_xact_lock(19780907, 26)').fetchone()[0]:
            raise RuntimeError('Wait until the Legal-BERT builder/verifier has finished')
        if schema(conn, False) == 'pgvector':
            return
        conn.execute('CREATE EXTENSION IF NOT EXISTS vector')
        # An array-only installation has the shared registry but no BGE tables.
        if not conn.execute("SELECT to_regclass('retrieval.schema_version')").fetchone()[0]:
            base = (HERE / 'schemas/retrieval/bge_schema.sql').read_text(encoding='utf-8')
            bootstrap = base.replace('CREATE SCHEMA retrieval;', '').replace(
                'CREATE TABLE retrieval.embedding_model (', 'CREATE TABLE IF NOT EXISTS retrieval.embedding_model (')
            conn.execute(bootstrap)
            conn.execute('INSERT INTO retrieval.schema_version VALUES (1,%s)', (text_hash(base),))
        common.schema(conn, False)

        for name in ('legalbert_fact_case', 'legalbert_fact_chunk', 'legalbert_issue'):
            conn.execute(f'DROP VIEW retrieval.active_{name}')
            conn.execute(f'ALTER TABLE retrieval.{name} DROP CONSTRAINT {name}_embedding_check')
            conn.execute(f'''ALTER TABLE retrieval.{name} ALTER COLUMN embedding
                TYPE vector(768) USING embedding::vector(768)''')
            conn.execute(f'''ALTER TABLE retrieval.{name} ADD CONSTRAINT {name}_embedding_check
                CHECK (abs(vector_norm(embedding)-1) < 0.0001)''')
            for vector, checksum in conn.execute(f'SELECT embedding,embedding_sha256 FROM retrieval.{name}'):
                if vector_hash(vector) != checksum:
                    raise RuntimeError(f'Conversion changed a vector in {name}')
        conn.execute('DROP FUNCTION retrieval.legalbert_unit_vector(real[])')
        script = ddl('pgvector')
        conn.execute(script[script.index('CREATE VIEW retrieval.active_legalbert_fact_case'):])
        conn.execute("""UPDATE retrieval.legalbert_schema_version SET storage='pgvector', checksum=%s
                        WHERE version=1""", (text_hash(script),))


if __name__ == '__main__':
    with common.connection() as connection:
        migrate(connection)
    print('Legal-BERT storage is pgvector. Run embed_legalbert.py verify to refresh the report.')
