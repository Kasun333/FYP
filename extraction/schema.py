"""Pydantic schema enforcing the exact 4-key JSON output structure."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class Parties(BaseModel):
    model_config = ConfigDict(extra="forbid")

    appellants_or_petitioners: list[str] = Field(
        default_factory=list,
        description="List of appellant or petitioner names.",
    )
    respondents: list[str] = Field(
        default_factory=list,
        description="List of respondent names.",
    )


class CaseCitation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cited_case_id: str | None = Field(
        default=None,
        description="Canonical dataset ID assigned by the offline citation resolver; leave null during extraction.",
    )

    case_name: str = Field(description="Party v. Party, OCR-corrected.")
    citation: str | None = Field(default=None, description="Year and report as written.")
    treatment: str = Field(
        default="cited",
        description="followed, applied, approved, distinguished, doubted, disapproved, overruled or cited.",
    )


class Authority(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_identifier: str | None = Field(
        default=None,
        description="Case identifier, e.g., SC Appeal No. 12/2018.",
    )
    court: str | None = Field(
        default=None,
        description="Court name, e.g., Supreme Court of Sri Lanka.",
    )
    court_level: str | None = Field(
        default=None,
        description="Supreme Court, Court of Appeal, High Court, District Court, Magistrate's Court or Other.",
    )
    judges: list[str] = Field(
        default_factory=list,
        description="List of judge names, including titles like J., P.C., CJ.",
    )
    parties: Parties = Field(default_factory=Parties)
    judgment_date: str | None = Field(
        default=None,
        description="Delivery date, YYYY-MM-DD (not the hearing dates).",
    )
    hearing_dates: list[str] = Field(
        default_factory=list,
        description="Argument/hearing dates from the heading.",
    )
    case_type: str | None = Field(
        default=None,
        description="One of the fixed case-type values listed in the prompt.",
    )
    outcome: str | None = Field(
        default=None,
        description="Final disposition, e.g. 'Appeal dismissed with costs'.",
    )
    counsel: list[str] = Field(
        default_factory=list,
        description="Counsel with the side they appeared for.",
    )
    procedural_history: list[str] = Field(
        default_factory=list,
        description="Ordered statements of how the case reached this court.",
    )
    cases_cited: list[CaseCitation] = Field(
        default_factory=list,
        description="Previous cases referred to, each once.",
    )
    other_authorities: list[str] = Field(
        default_factory=list,
        description="Textbooks, treatises and foreign sources relied on.",
    )


class LawReference(BaseModel):
    model_config = ConfigDict(extra="forbid")

    statute: str = Field(
        description="Name of Act, Ordinance, Constitution, or Regulation.",
    )
    sections: list[str] = Field(
        default_factory=list,
        description="Specific articles, sections, or subsections mentioned.",
    )
    application: str | None = Field(
        default=None,
        description="One sentence: what the provision was relied on for in this case.",
    )


class LegalIssue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    issue: str = Field(description="The question decided, stated neutrally.")
    holding: str = Field(description="The court's answer and key reason, or 'Not decided'.")


class LegalExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    authority: Authority
    facts: list[str] = Field(default_factory=list)
    laws: list[LawReference] = Field(default_factory=list)
    legal_issues: list[LegalIssue] = Field(default_factory=list)
