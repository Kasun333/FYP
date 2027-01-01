"""Short transactions for pooled Neon connections. No transaction spans an API call."""
import json
from uuid import uuid4

from psycopg.types.json import Jsonb

from .store import HERE


def setup(db, dataset, protocol, model, settings, ledger):
    with db.transaction():
        # Serialize first installation only, including when two CLIs start together.
        db.execute("SELECT pg_advisory_xact_lock(19780907, 63)")
        db.execute((HERE / "workers.sql").read_text(encoding="utf8"))
        db.execute("""INSERT INTO fr_relevance.protocol(protocol_id,model,settings)
            VALUES (%s,%s,%s) ON CONFLICT DO NOTHING""", (protocol, model, Jsonb(settings)))
        # Import the previous client's local deferral list without overwriting leases.
        if ledger.exists():
            entries = [json.loads(line) for line in ledger.read_text(encoding="utf8").splitlines()
                       if line.strip()]
            db.execute("""INSERT INTO fr_relevance.label_claim
                (dataset_id,query_id,result_id,protocol_id,oversized)
                SELECT r.dataset_id,r.query_id,r.result_id,%s,true
                FROM jsonb_array_elements(%s) AS entry
                JOIN fr_relevance.result r
                  ON r.query_id=entry->>0 AND r.result_id=entry->>1
                WHERE r.dataset_id=%s AND r.hybrid_rank IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM fr_relevance.label l WHERE
                    (l.dataset_id,l.query_id,l.result_id)=(r.dataset_id,r.query_id,r.result_id)
                    AND l.protocol_id=%s)
                ON CONFLICT DO NOTHING""", (protocol, Jsonb(entries), dataset, protocol))


def claim(db, dataset, protocol, skip_oversized):
    """Lock a candidate only until its unique, expiring lease is committed."""
    while True:
        with db.transaction():
            row = db.execute("""
                SELECT r.query_id,r.result_id
                FROM fr_relevance.result r
                LEFT JOIN fr_relevance.label_claim c ON
                  (c.dataset_id,c.query_id,c.result_id)=(r.dataset_id,r.query_id,r.result_id)
                  AND c.protocol_id=%s
                WHERE r.dataset_id=%s AND r.hybrid_rank IS NOT NULL
                  AND (c.expires_at IS NULL OR c.expires_at <= now())
                  AND (NOT %s OR c.oversized IS NOT TRUE)
                  AND NOT EXISTS (
                    SELECT 1 FROM fr_relevance.label l WHERE
                    (l.dataset_id,l.query_id,l.result_id)=(r.dataset_id,r.query_id,r.result_id)
                    AND l.protocol_id=%s)
                ORDER BY md5(r.query_id || '/' || r.result_id),r.query_id,r.result_id
                LIMIT 1 FOR UPDATE OF r SKIP LOCKED""",
                (protocol, dataset, skip_oversized, protocol)).fetchone()
            if not row:
                return None
            job = (dataset, *row, protocol, uuid4())
            # A competing transaction may have finished after the SELECT snapshot.
            owned = db.execute("""INSERT INTO fr_relevance.label_claim AS c
                (dataset_id,query_id,result_id,protocol_id,owner,expires_at)
                SELECT %s,%s,%s,%s,%s,now()+interval '5 minutes'
                WHERE NOT EXISTS (SELECT 1 FROM fr_relevance.label
                  WHERE (dataset_id,query_id,result_id,protocol_id)=(%s,%s,%s,%s))
                ON CONFLICT (dataset_id,query_id,result_id,protocol_id) DO UPDATE
                SET owner=excluded.owner, expires_at=excluded.expires_at
                WHERE (c.expires_at IS NULL OR c.expires_at <= now())
                  AND (NOT %s OR NOT c.oversized)
                RETURNING owner""", (*job, *job[:4], skip_oversized)).fetchone()
            if owned:
                texts = db.execute("""SELECT query_facts,result_facts FROM fr_relevance.pairs
                    WHERE (dataset_id,query_id,result_id)=(%s,%s,%s)""", job[:3]).fetchone()
                return job, texts


OWNER = "(dataset_id,query_id,result_id,protocol_id,owner)=(%s,%s,%s,%s,%s)"


def release(db, job, *, oversized=False):
    # A stale worker must never release another worker's lease.
    if oversized:
        db.execute(f"""UPDATE fr_relevance.label_claim
            SET oversized=true,owner=NULL,expires_at=NULL WHERE {OWNER}""", job)
    else:
        db.execute(f"DELETE FROM fr_relevance.label_claim WHERE {OWNER}", job)


def complete(db, job, result):
    grade, reason, response_id, usage = result
    with db.transaction():
        owned = db.execute(f"""DELETE FROM fr_relevance.label_claim
            WHERE {OWNER} AND expires_at > now() RETURNING owner""", job).fetchone()
        if not owned:
            raise RuntimeError("Pair lease expired or was reassigned. Stale result discarded.")
        db.execute("""INSERT INTO fr_relevance.label
            (dataset_id,query_id,result_id,protocol_id,grade,justification,response_id,token_usage)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""",
            (*job[:4], grade, reason, response_id, Jsonb(usage)))


def renew(db, job):
    """Check ownership and extend the lease before retrying a request."""
    renewed = db.execute(f"""UPDATE fr_relevance.label_claim
        SET expires_at=now()+interval '5 minutes' WHERE {OWNER} AND expires_at > now()
        RETURNING owner""", job).fetchone()
    if not renewed:
        raise RuntimeError("Lost pair lease before retrying.")


def defer_retry(db, job, seconds):
    """Leave a repeatedly throttled pair pending until its retry time."""
    db.execute(f"""UPDATE fr_relevance.label_claim
        SET expires_at=clock_timestamp()+%s * interval '1 second' WHERE {OWNER}""",
        (seconds, *job))
