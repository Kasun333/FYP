"""Pydantic schemas for the legislation dataset.

Three levels are kept apart (FRBR idea used in legal informatics):
  Instrument       - the law itself (LK-ACT-2006-10)
  LanguageVersion  - its text in one language (only English is collected for now)
  SourceFile       - one exact original file (identified by SHA-256), with every place it was found

Every machine-produced value carries a ProvenanceLevel so that machine-extracted, machine-inferred
and human-verified information are never confused.
"""
from __future__ import annotations

from datetime import date
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = "0.1.0"


# ----------------------------------------------------------------------------- controlled values
class InstrumentType(str, Enum):
    CONSTITUTION = "CONSTITUTION"
    PRINCIPAL_ACT = "PRINCIPAL_ACT"
    AMENDMENT_ACT = "AMENDMENT_ACT"
    ORDINANCE = "ORDINANCE"
    LAW = "LAW"
    REGULATION = "REGULATION"
    RULE = "RULE"
    ORDER = "ORDER"
    OTHER = "OTHER"


class ActSubtype(str, Enum):
    AMENDING = "AMENDING"
    CONSTITUTIONAL_AMENDMENT = "CONSTITUTIONAL_AMENDMENT"
    REPEALING = "REPEALING"


class Representation(str, Enum):
    ORIGINAL = "ORIGINAL"                    # the instrument as enacted/published
    CONSOLIDATED = "CONSOLIDATED"            # text with amendments incorporated (never an original)
    REVISED_EDITION = "REVISED_EDITION"      # e.g. Legislative Enactments 1956 / 1980
    CONTAINER_VOLUME = "CONTAINER_VOLUME"    # bound volume holding many original instruments
    BILL = "BILL"


class TextLayer(str, Enum):
    DIGITAL = "DIGITAL"        # selectable text of good quality
    SCANNED = "SCANNED"        # page images, no usable text layer
    MIXED = "MIXED"
    GARBLED = "GARBLED"        # text layer present but unreadable (e.g. legacy fonts)
    UNKNOWN = "UNKNOWN"


class ProvenanceLevel(str, Enum):
    SOURCE_METADATA = "SOURCE_METADATA"      # copied from the publisher's listing
    MACHINE_EXTRACTED = "MACHINE_EXTRACTED"  # read directly from document text
    MACHINE_INFERRED = "MACHINE_INFERRED"    # derived by rules/heuristics
    HUMAN_VERIFIED = "HUMAN_VERIFIED"


class VerificationStatus(str, Enum):
    PENDING = "PENDING"
    AUTO_CHECKED = "AUTO_CHECKED"            # passed automatic consistency checks - NOT legal verification
    VERIFIED = "VERIFIED"                    # checked by a person against the original
    REJECTED = "REJECTED"


class LegalStatus(str, Enum):
    IN_FORCE = "IN_FORCE"
    REPEALED = "REPEALED"
    PARTIALLY_REPEALED = "PARTIALLY_REPEALED"
    EXPIRED = "EXPIRED"
    NOT_YET_IN_FORCE = "NOT_YET_IN_FORCE"
    UNKNOWN = "UNKNOWN"
    REQUIRES_VERIFICATION = "REQUIRES_VERIFICATION"


class DateType(str, Enum):
    CERTIFICATION = "CERTIFICATION"          # Speaker's certificate (Acts)
    ENACTMENT = "ENACTMENT"                  # e.g. Governor's assent (Ordinances)
    PUBLICATION = "PUBLICATION"              # Gazette / supplement date
    COMMENCEMENT = "COMMENCEMENT"
    PROVISION_COMMENCEMENT = "PROVISION_COMMENCEMENT"


class RelationshipType(str, Enum):
    AMENDS = "AMENDS"
    REPEALS = "REPEALS"
    PARTIALLY_REPEALS = "PARTIALLY_REPEALS"
    MADE_UNDER = "MADE_UNDER"                # subsidiary legislation -> enabling Act
    COMMENCES = "COMMENCES"
    CONSOLIDATES = "CONSOLIDATES"
    REFERS_TO = "REFERS_TO"


class AmendmentOperation(str, Enum):
    INSERTION = "INSERTION"
    SUBSTITUTION = "SUBSTITUTION"
    DELETION = "DELETION"
    REPEAL = "REPEAL"
    ADDITION = "ADDITION"
    MODIFICATION = "MODIFICATION"
    RENUMBERING = "RENUMBERING"              # "by the renumbering of that section as subsection (1)"
    OTHER = "OTHER"


class ProvisionKind(str, Enum):
    PREAMBLE = "PREAMBLE"
    LONG_TITLE = "LONG_TITLE"
    ENACTING_FORMULA = "ENACTING_FORMULA"
    PART = "PART"
    CHAPTER = "CHAPTER"
    SECTION = "SECTION"                      # also used for Articles / Regulations / Rules (see unit_name)
    SUBSECTION = "SUBSECTION"
    PARAGRAPH = "PARAGRAPH"
    SUBPARAGRAPH = "SUBPARAGRAPH"
    SCHEDULE = "SCHEDULE"
    APPENDIX = "APPENDIX"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", use_enum_values=True)


# ----------------------------------------------------------------------------- provenance & files
class Provenance(Strict):
    """One place where an exact file was obtained."""
    source_name: str                         # key in config/sources.yaml
    institution: str
    authority: str                           # PRIMARY | SECONDARY_SCAN | ...
    source_record_key: str                   # links to registry/source_records.jsonl
    source_page_url: Optional[str] = None    # listing/landing page
    document_url: str                        # the URL the bytes were downloaded from
    retrieved_at: str
    http_status: int
    content_type: Optional[str] = None


class SourceFile(Strict):
    """An immutable original file. file_id is content-addressed, so the same bytes = same record."""
    schema_version: str = SCHEMA_VERSION
    file_id: str                             # F-<first 16 hex of sha256>
    sha256: str
    size_bytes: int
    media_type: str = "application/pdf"
    original_filename: str
    stored_path: str                         # relative to data/
    page_count: Optional[int] = None
    pdf_metadata: dict[str, Any] = Field(default_factory=dict)
    representation: Representation = Representation.ORIGINAL
    language: str = "ENGLISH"
    first_stored_at: str
    provenance: list[Provenance] = Field(default_factory=list)
    # filled by the extraction stage
    text_layer: TextLayer = TextLayer.UNKNOWN
    pages_needing_ocr: list[int] = Field(default_factory=list)


class SourceRecord(Strict):
    """A raw listing record exactly as the source returned it (kept verbatim for traceability)."""
    record_key: str                          # stable, e.g. documents_gov_lk:act:<uuid>:ENGLISH
    source_name: str
    sample_key: Optional[str] = None
    discovered_at: str
    source_page_url: Optional[str] = None
    document_url: Optional[str] = None       # None => listed but no file available
    original_filename: Optional[str] = None
    language: str = "ENGLISH"
    listing_title: Optional[str] = None
    listing_number: Optional[str] = None
    listing_year: Optional[int] = None
    listing_date: Optional[str] = None
    category_hint: Optional[str] = None      # what the source section suggests - weak evidence only
    container_volume: bool = False
    raw: dict[str, Any] = Field(default_factory=dict)


# ----------------------------------------------------------------------------- instrument metadata
class Evidence(Strict):
    file_id: Optional[str] = None
    page: Optional[int] = None               # 1-based page within the source file
    text: Optional[str] = None               # verbatim snippet supporting the value


class Classification(Strict):
    value: InstrumentType
    subtype: Optional[ActSubtype] = None
    confidence: float
    method: str
    evidence: list[str] = Field(default_factory=list)
    needs_review: bool
    provenance_level: ProvenanceLevel = ProvenanceLevel.MACHINE_INFERRED


class DateRecord(Strict):
    date_type: DateType
    value: Optional[date] = None
    raw_text: Optional[str] = None
    provision_ref: Optional[str] = None      # for provision-specific commencement
    depends_on: Optional[str] = None         # e.g. "Order by the Minister published in the Gazette"
    evidence: Optional[Evidence] = None
    provenance_level: ProvenanceLevel = ProvenanceLevel.MACHINE_EXTRACTED


class StatusRecord(Strict):
    status: LegalStatus = LegalStatus.UNKNOWN
    provision_ref: Optional[str] = None
    as_of: Optional[date] = None
    basis: Optional[str] = None
    verification_source: Optional[str] = None
    verified_by: Optional[str] = None
    verified_date: Optional[date] = None
    provenance_level: Optional[ProvenanceLevel] = None


class FileRef(Strict):
    """A file, or a page range within a file (for instruments inside bound volumes)."""
    file_id: str
    page_start: Optional[int] = None         # 1-based, inclusive
    page_end: Optional[int] = None
    representation: Representation = Representation.ORIGINAL
    segmentation: Optional[dict[str, Any]] = None


class LanguageVersion(Strict):
    language: str = "ENGLISH"
    title_in_language: Optional[str] = None
    files: list[FileRef] = Field(default_factory=list)


class Instrument(Strict):
    schema_version: str = SCHEMA_VERSION
    legislation_id: str
    id_basis: str                            # how the id was formed, e.g. "number/year from document text"
    title: Optional[str] = None
    short_title: Optional[str] = None
    long_title: Optional[str] = None
    official_citation: Optional[str] = None  # verbatim, e.g. "Inland Revenue Act, No. 10 of 2006"
    number: Optional[str] = None             # official number as printed (string: '0', '2371/13', ...)
    year: Optional[int] = None
    jurisdiction: str = "Sri Lanka"
    classification: Optional[Classification] = None
    parent_instrument_id: Optional[str] = None
    gazette_reference: Optional[str] = None
    language_versions: list[LanguageVersion] = Field(default_factory=list)
    dates: list[DateRecord] = Field(default_factory=list)
    legal_status: list[StatusRecord] = Field(default_factory=lambda: [StatusRecord()])
    source_record_keys: list[str] = Field(default_factory=list)
    sample_key: Optional[str] = None
    review_flags: list[str] = Field(default_factory=list)
    metadata_checks: dict[str, Any] = Field(default_factory=dict)
    created_at: str
    updated_at: str


# ----------------------------------------------------------------------------- extracted text
class TextLine(Strict):
    text: str
    bbox: tuple[float, float, float, float]  # PDF points (x0, y0, x1, y1)
    size: Optional[float] = None             # font size (digital text only)
    bold: Optional[bool] = None
    conf: Optional[float] = None             # mean OCR word confidence for the line
    font: Optional[str] = None
    flags: list[str] = Field(default_factory=list)   # e.g. LEGACY_SINHALA_FONT


class PageText(Strict):
    page: int                                # 1-based
    method: str                              # pymupdf_text_layer | tesseract_ocr
    width: float
    height: float
    text: str                                # verbatim text, reading order
    lines: list[TextLine]
    n_chars: int
    english_quality: Optional[float] = None
    ocr_mean_conf: Optional[float] = None
    low_conf_words: Optional[int] = None
    needs_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)


class ExtractionResult(Strict):
    schema_version: str = SCHEMA_VERSION
    file_id: str
    sha256: str
    page_count: int
    text_layer: TextLayer
    methods: dict[str, int]                  # method -> number of pages
    ocr: Optional[dict[str, Any]] = None     # engine, version, languages, dpi, psm, date
    config_hash: str
    processed_at: str
    pages: list[PageText]


# ----------------------------------------------------------------------------- structure
class Provision(Strict):
    provision_id: str                        # e.g. LK-ACT-2006-10/en/s5/ss2/pa
    kind: ProvisionKind
    unit_name: Optional[str] = None          # Section / Article / Regulation / Rule
    label: Optional[str] = None              # number exactly as printed: "5", "5A", "(2)", "(a)", "I"
    heading: Optional[str] = None            # marginal note / heading text as printed
    text: str = ""                           # verbatim text of this provision incl. children
    own_text: str = ""                       # text before the first child
    page_start: Optional[int] = None         # 1-based page within the source file
    page_end: Optional[int] = None
    extraction_method: Optional[str] = None
    ocr_mean_conf: Optional[float] = None
    children: list["Provision"] = Field(default_factory=list)


class StructuredDocument(Strict):
    schema_version: str = SCHEMA_VERSION
    legislation_id: str
    version_id: str                          # <legislation_id>/en
    language: str = "ENGLISH"
    source_file: FileRef
    unit_name: str
    title_block: Optional[str] = None
    long_title: Optional[str] = None
    preamble: Optional[str] = None
    enacting_formula: Optional[str] = None
    body: list[Provision] = Field(default_factory=list)
    schedules: list[Provision] = Field(default_factory=list)
    closing_text: Optional[str] = None       # attestation, e.g. "Passed in Council ... Assented to ..."
    editorial_notes: list[dict[str, Any]] = Field(default_factory=list)   # footnotes added by an editor
    unattached_margin_notes: list[dict[str, Any]] = Field(default_factory=list)
    parse_warnings: list[str] = Field(default_factory=list)
    parser_version: str
    config_hash: str
    generated_at: str


# ----------------------------------------------------------------------------- relationships
class AffectedProvision(Strict):
    section: Optional[str] = None            # in the TARGET instrument (Section/Article no.)
    subsection: Optional[str] = None
    paragraph: Optional[str] = None
    subparagraph: Optional[str] = None
    operation: AmendmentOperation
    original_wording: Optional[str] = None
    new_wording: Optional[str] = None
    instruction_text: str                    # verbatim amending instruction
    instruction_label: Optional[str] = None  # e.g. "2(1)(a)" = section 2, item (1), sub-item (a) of the amending Act
    context_text: Optional[str] = None       # umbrella words that give the location, e.g. "in paragraph (b) of that section"
    scope: str = "PROVISION"                 # PROVISION | ACT_WIDE ("wherever ... occur in the principal enactment")
    unit: Optional[str] = None               # SECTION | ARTICLE | CHAPTER | SCHEDULE | RULE | REGULATION
    effective_date: Optional[date] = None    # provision-specific commencement, if the instruction states one
    effective_date_basis: Optional[str] = None
    source_section: Optional[str] = None     # section of the amending instrument
    source_page: Optional[int] = None
    target_provision_found: Optional[bool] = None   # auto-check against parsed target, if available


class Relationship(Strict):
    schema_version: str = SCHEMA_VERSION
    relationship_id: str                     # deterministic hash -> reruns never duplicate
    relationship_type: RelationshipType
    source_id: str                           # instrument that amends/repeals/is made under
    target_id: Optional[str] = None          # derived from the citation text; None if unparseable
    target_citation: str                     # verbatim citation in the source document
    target_in_dataset: bool = False
    affected_provisions: list[AffectedProvision] = Field(default_factory=list)
    effective_date: Optional[date] = None
    commencement_dependency: Optional[str] = None
    evidence: Evidence
    extractor: str
    provenance_level: ProvenanceLevel = ProvenanceLevel.MACHINE_INFERRED
    verification_status: VerificationStatus = VerificationStatus.PENDING
    notes: list[str] = Field(default_factory=list)


Provision.model_rebuild()
