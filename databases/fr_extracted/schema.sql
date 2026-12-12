CREATE SCHEMA fr;

CREATE TABLE fr.schema_version (
    version integer PRIMARY KEY,
    checksum text NOT NULL
);

CREATE TABLE fr.judgment (
    case_id text PRIMARY KEY,
    case_name text,
    manifest_year integer,
    case_identifier text,
    court text,
    court_level text,
    judgment_date_text text,
    judgment_date date,
    case_type text,
    outcome text,
    extraction_path text NOT NULL UNIQUE,
    extraction_sha256 text NOT NULL CHECK (length(extraction_sha256) = 64),
    pdf_path text,
    clean_text_path text,
    source_url text,
    pdf_sha256 text,
    clean_text_sha256 text
);

CREATE TABLE fr.party (
    case_id text REFERENCES fr.judgment ON DELETE CASCADE,
    role text CHECK (role IN ('appellants_or_petitioners', 'respondents')),
    ordinal integer CHECK (ordinal > 0),
    name text NOT NULL,
    PRIMARY KEY (case_id, role, ordinal)
);

CREATE TABLE fr.judge (
    case_id text REFERENCES fr.judgment ON DELETE CASCADE,
    ordinal integer CHECK (ordinal > 0),
    name text NOT NULL,
    PRIMARY KEY (case_id, ordinal)
);

CREATE TABLE fr.counsel (
    case_id text REFERENCES fr.judgment ON DELETE CASCADE,
    ordinal integer CHECK (ordinal > 0),
    appearance text NOT NULL,
    PRIMARY KEY (case_id, ordinal)
);

CREATE TABLE fr.hearing (
    case_id text REFERENCES fr.judgment ON DELETE CASCADE,
    ordinal integer CHECK (ordinal > 0),
    hearing_date_text text NOT NULL,
    PRIMARY KEY (case_id, ordinal)
);

CREATE TABLE fr.procedural_history (
    case_id text REFERENCES fr.judgment ON DELETE CASCADE,
    ordinal integer CHECK (ordinal > 0),
    event text NOT NULL,
    PRIMARY KEY (case_id, ordinal)
);

CREATE TABLE fr.fact (
    case_id text REFERENCES fr.judgment ON DELETE CASCADE,
    ordinal integer CHECK (ordinal > 0),
    fact text NOT NULL,
    PRIMARY KEY (case_id, ordinal)
);

CREATE TABLE fr.legal_issue (
    case_id text REFERENCES fr.judgment ON DELETE CASCADE,
    ordinal integer CHECK (ordinal > 0),
    issue text NOT NULL,
    holding text NOT NULL,
    PRIMARY KEY (case_id, ordinal)
);

CREATE TABLE fr.law (
    case_id text REFERENCES fr.judgment ON DELETE CASCADE,
    ordinal integer CHECK (ordinal > 0),
    statute text NOT NULL,
    application text,
    PRIMARY KEY (case_id, ordinal)
);

CREATE TABLE fr.law_provision (
    case_id text,
    law_ordinal integer,
    ordinal integer CHECK (ordinal > 0),
    provision text NOT NULL,
    PRIMARY KEY (case_id, law_ordinal, ordinal),
    FOREIGN KEY (case_id, law_ordinal) REFERENCES fr.law ON DELETE CASCADE
);

CREATE TABLE fr.case_citation (
    case_id text REFERENCES fr.judgment ON DELETE CASCADE,
    ordinal integer CHECK (ordinal > 0),
    case_name text NOT NULL,
    citation text,
    treatment text NOT NULL,
    PRIMARY KEY (case_id, ordinal)
);

CREATE TABLE fr.other_authority (
    case_id text REFERENCES fr.judgment ON DELETE CASCADE,
    ordinal integer CHECK (ordinal > 0),
    authority text NOT NULL,
    PRIMARY KEY (case_id, ordinal)
);

CREATE INDEX law_provision_text_idx ON fr.law_provision (provision);
CREATE INDEX judgment_date_idx ON fr.judgment (judgment_date);
