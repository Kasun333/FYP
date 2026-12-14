-- Bootstrap only on a fresh server without the pgvector extension.
CREATE SCHEMA IF NOT EXISTS retrieval;
CREATE TABLE IF NOT EXISTS retrieval.embedding_model (
    model_version_id text PRIMARY KEY,
    model_name text NOT NULL,
    revision text NOT NULL,
    dimensions integer NOT NULL CHECK (dimensions > 0),
    configuration jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);

CREATE FUNCTION retrieval.legalbert_unit_vector(v real[]) RETURNS boolean
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE AS $$
    SELECT array_ndims(v) = 1 AND array_lower(v, 1) = 1 AND cardinality(v) = 768
       AND count(x) = 768 AND abs(sqrt(sum(x::double precision * x)) - 1) < 0.0001
    FROM unnest(v) AS x
$$;
