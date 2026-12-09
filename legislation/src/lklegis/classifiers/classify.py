"""Rule-based document classification from document TEXT (title, long title, enacting words).

File names are never used. Listing categories are weak evidence only, used to detect conflicts.
Every result records its evidence and confidence; low-confidence results are flagged for review.
"""
from __future__ import annotations

import re

from ..models import Classification
from ..utils.config import load_config


def _review(conf: float) -> bool:
    return conf < load_config("categories")["classification_rules"]["review_threshold"]


def classify(features: dict) -> Classification:
    """features: doc_kind, short_title, long_title, cover_title, gazette_kind, amends_other_instrument,
    listing_hint."""
    kind = features.get("doc_kind")
    st = (features.get("short_title") or features.get("cover_title") or "")
    lt = (features.get("long_title") or "")
    ev: list[str] = []

    def done(value, conf, method, subtype=None):
        hint = features.get("listing_hint")
        flags = list(ev)
        conflict = (hint == "ACT" and value not in ("PRINCIPAL_ACT", "AMENDMENT_ACT")) or \
                   (hint == "EXTRAORDINARY_GAZETTE" and value in ("PRINCIPAL_ACT", "AMENDMENT_ACT", "CONSTITUTION"))
        if conflict:
            flags.append(f"conflicts with source listing category {hint!r}")
            conf = min(conf, 0.6)
        return Classification(value=value, subtype=subtype, confidence=round(conf, 2), method=method,
                              evidence=flags, needs_review=_review(conf) or conflict)

    if kind == "constitution":
        ev.append("title: 'The Constitution of the Democratic Socialist Republic of Sri Lanka'")
        return done("CONSTITUTION", 0.95, "title_rule")

    if kind == "constitutional_amendment":
        ev.append(f"short title: {st!r}")
        conf = 0.9
        if re.match(r"an act to amend the constitution", lt, re.I):
            ev.append("long title begins 'An Act to amend the Constitution'")
            conf = 0.97
        return done("AMENDMENT_ACT", conf, "title+long_title_rule", "CONSTITUTIONAL_AMENDMENT")

    if kind == "act":
        amend_t = bool(re.search(r"\(\s*amend", st, re.I))
        repeal_t = bool(re.search(r"\(\s*repeal\s*\)", st, re.I))
        amend_lt = bool(re.match(r"an\s+act\s+to\s+amend", lt, re.I))
        if amend_t:
            ev.append("short title contains '(Amendment)'")
        if amend_lt:
            ev.append("long title begins 'An Act to amend'")
        if repeal_t:
            ev.append("short title contains '(Repeal)'")
            return done("AMENDMENT_ACT", 0.7, "title_rule", "REPEALING")
        if amend_t and amend_lt:
            return done("AMENDMENT_ACT", 0.96, "title+long_title_rule", "AMENDING")
        if amend_lt:
            return done("AMENDMENT_ACT", 0.82, "long_title_rule", "AMENDING")
        if amend_t:
            ev.append("long title does not confirm the amendment")
            return done("AMENDMENT_ACT", 0.72, "title_rule", "AMENDING")
        if lt:
            ev.append("long title does not begin 'An Act to amend'")
            return done("PRINCIPAL_ACT", 0.88, "long_title_rule")
        ev.append("no long title found")
        return done("PRINCIPAL_ACT", 0.6, "default_rule")

    if kind == "ordinance":
        ev.append("enacting form 'An Ordinance to ...'")
        return done("ORDINANCE", 0.92, "enacting_form_rule",
                    "AMENDING" if re.match(r"an\s+ordinance\s+to\s+amend", lt, re.I) else None)

    if kind == "gazette":
        gk = features.get("gazette_kind")
        mapping = {"REGULATIONS": "REGULATION", "REGULATION": "REGULATION", "RULES": "RULE", "RULE": "RULE",
                   "ORDER": "ORDER", "ORDERS": "ORDER"}
        if gk in mapping:
            ev.append(f"heading '{gk} made by ...'")
            sub = "AMENDING" if features.get("amends_other_instrument") else None
            if sub:
                ev.append("text amends an earlier instrument")
            return done(mapping[gk], 0.88, "made_by_heading_rule", sub)
        ev.append("gazette notice without a recognised 'Regulations/Rules/Order made by' heading")
        return done("OTHER", 0.4, "default_rule")

    ev.append(f"unrecognised document kind {kind!r}")
    return done("OTHER", 0.3, "default_rule")
