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
    judges: list[str] = Field(
        default_factory=list,
        description="List of judge names, including titles like J., P.C., CJ.",
    )
    parties: Parties = Field(default_factory=Parties)
    judgment_date: str | None = Field(
        default=None,
        description="YYYY-MM-DD if determinable, else exact text from judgment.",
    )
    case_type: str | None = Field(
        default=None,
        description="e.g., Fundamental Rights, Writ, Civil Appeal, Criminal Appeal.",
    )
    citations: list[str] = Field(
        default_factory=list,
        description="List of previous cases cited and legal authorities referenced.",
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


class LegalExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    authority: Authority
    facts: list[str] = Field(default_factory=list)
    laws: list[LawReference] = Field(default_factory=list)
    legal_issues: list[str] = Field(default_factory=list)
