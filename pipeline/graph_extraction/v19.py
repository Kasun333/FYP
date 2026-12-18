"""Context-sensitive additions to the v16 single-judgment pipeline."""

from __future__ import annotations

from collections import Counter, defaultdict
import re

from . import v18
from .common import fingerprint
from .merge import combine_sources, normalized, title_key
from .validate import ground_quote, validate_references


FACTS = """

Keep applications, respondents, selection rounds, dates and examples separate. Use each
application number verbatim. A first selection can be cancelled before a final rejection.
Preserve both. For "former", "latter" or a correction, cite the antecedent too. Never
guess a damaged number. A denial of an allegation is not an admission. Attribute affidavit
statements to the deponent, submissions to counsel's side, and findings to the deciding
judge. ORDERED requires an actual judicial disposition. FILED requires a filing. Preserve
withdrawn allegations, the surviving issue, separate opinions and express concurrences.
Only the supplied passages establish facts. Write names rather than graph IDs in prose."""
LINKS = """

Quote the passage IDs for BOTH endpoints of each link. Use only fact IDs as endpoints.
A premise SUPPORTS the conclusion, never the reverse. An allegation and its direct denial
are OPPOSED_BY. Parallel examples, list entries and two statements from an affidavit do
not establish support. Use PRECEDES for established chronology. Causation needs an
express causal statement about both events. Link a reason to an outcome only within
the same opinion. Include a cited judgment's express treatment, including a headnote's
'followed'. Exclude the present case and legislation from the citations array."""
GAPS = """

Check each named person, application number and stage separately. Mark a missing
selection, cancellation, correction, denial or withdrawal MISSING even if another
event in the same passage is already cited. Do not generate explanations."""
APPLICATION = re.compile(r"\b(?:case|petition|appeal|application)\s+(?:no\.?\s*)?(\d+)\b", re.I)
EVENT = re.compile(r"\b(?:select(?:ed|ees?)|cancelled|canceled|revoked|withdrawn|retracted|"
                   r"mistakenly|denying|overruled|conceded|abandoned|rescinded|refused)\b", re.I)
CONTEXT = re.compile(r"\b(?:former|latter) (?:statement|allegation|claim|contention|submission)|"
                     r"\b(?:mistakenly|erroneously|withdrawn|denying|affidavits?|dissent(?:ing)?|"
                     r"petitioners|applicants|selectees?|cancelled|overruled|retracted)\b", re.I)
CORRECTION = re.compile(r"\b(?:former|latter) (?:allegation|statement|claim|contention)\b.*"
                        r"\b(?:mistaken|mistakenly|wrong|incorrect|withdrawn)\b", re.I)
ORDER = re.compile(r"\b(?:dismiss(?:ed|al)?|costs|allow(?:ed)? (?:the |this )?(?:appeal|application)|"
                   r"(?:appeal|petition|application)s? (?:is |are |was |were )?(?:allowed|refused|granted)|"
                   r"(?:i|we|court) (?:hereby )?(?:order|direct|award|grant|refuse)\w*|"
                   r"(?:relief|writ|bail|leave|compensation) (?:is |was )?(?:granted|refused|awarded)|"
                   r"shall (?:pay|issue|release)|ordered (?:that|to)|quash(?:ed)?|set aside)\b", re.I)
FILING = re.compile(r"\b(?:fil(?:ed|ing|es)|lodged|instituted|presented)\b", re.I)
OPINION = re.compile(r"\b(?:i|we) (?:find|hold|think|agree|concur|would|cannot|fail|"
                     r"consider|see|dismiss|accept|reject|do not|(?:am|are) of the view)\b|\b(?:before us|appears? to (?:me|us)|"
                     r"in (?:my|our) (?:view|opinion)|(?:the )?court (?:held|found|decided))\b", re.I)
GAP_LIMIT = 4
POLICY = fingerprint([FACTS, LINKS, GAPS, APPLICATION.pattern, EVENT.pattern, CONTEXT.pattern,
                      CORRECTION.pattern, ORDER.pattern, FILING.pattern, OPINION.pattern, GAP_LIMIT, 1])


def context_rules(quotes):
    text = " ".join(q["evidence_text"] for q in quotes.values())
    return FACTS if CONTEXT.search(text) or len(set(APPLICATION.findall(text))) > 1 else ""


def add_context(payload, quotes):
    """Include up to three previous sentences for anaphora. Keep the question narrowly scoped."""
    keys = list(quotes)
    selected = set(payload["passages"])
    for target in payload["targets"]:
        pos = keys.index(target)
        if CORRECTION.search(quotes[target]["evidence_text"]):
            selected.update(keys[max(0, pos-3):pos])
    payload["passages"] = {k: q["evidence_text"] for k, q in quotes.items() if k in selected}


def coverage_gaps(graph, quotes):
    """Spend a bounded number of extra requests on specific omitted events."""
    cited = defaultdict(list)
    for row in graph["facts"]:
        for q in row["source"]:
            cited[q["start_char"]].append(row["description"])
    candidates = []
    for key, q in quotes.items():
        text = q["evidence_text"]
        if not (EVENT.search(text) or CORRECTION.search(text)):
            continue
        descriptions = " ".join(cited[q["start_char"]])
        numbers = set(APPLICATION.findall(text))
        missing_numbers = numbers - set(APPLICATION.findall(descriptions))
        if CORRECTION.search(text) and not any(
            q in row["source"] and any(s["start_char"] < q["start_char"] for s in row["source"])
            and re.search(r"\b(?:mistak\w*|incorrect|withdrawn|corrected)\b", row["description"], re.I)
            for row in graph["facts"]
        ):
            priority = 0
        elif missing_numbers:
            priority = 1
        elif not descriptions:
            priority = 2
        else:
            continue
        candidates.append((priority, q["start_char"], key))
    return {k for _, _, k in sorted(candidates)[:GAP_LIMIT]}


def _audit_fact(row, review):
    """Correct explicit label conflicts. Keep uncertain claims available for source review."""
    text = row["description"]
    evidence = " ".join(q["evidence_text"] for q in sorted(row["source"], key=lambda q: q["start_char"]))
    key = row["fact_id"]
    issue = v18.evidence_issue(row)
    if issue:
        review["warnings"].append(f"{key}: {issue}.")
    if set(APPLICATION.findall(text)) - set(APPLICATION.findall(evidence)):
        review["warnings"].append(f"{key}: verify application number against the cited evidence.")
    if CORRECTION.search(evidence):
        review["warnings"].append(f"{key}: check the antecedent of the correction and the party affected.")
    if re.search(r"\b(?:den(?:y|ied|ying)|did not|do not|does not)\b", evidence, re.I) and not re.search(
        r"\b(?:no|not|never|without|den\w+|incorrect\w*|wrong\w*|disput\w*|reject\w*)\b", text, re.I
    ):
        review["warnings"].append(f"{key}: possible omitted denial or negative qualification.")
    before = {k: row[k] for k in ("source_type", "fact_type", "legal_status", "export_legal_status", "attribution")}
    status = row["export_legal_status"]
    match = v18.SUBMISSION.match(evidence)
    if match and not OPINION.search(evidence):
        v18._speaker(row, "RESPONDENT" if match[1].lower() == "respondent" else "PETITIONER")
    if (status == "ORDERED" and not ORDER.search(evidence)
            or status == "FILED" and not FILING.search(text)):
        if row["source_type"] in v18.PARTY.values():
            row.update(legal_status="ALLEGED", export_legal_status="ARGUED", fact_type="CONTENTION")
        elif row["source_type"] == "COURT_FINDING" and OPINION.search(evidence):
            row.update(legal_status="FOUND", export_legal_status="COURT_FINDING", fact_type="DECISION")
        else:
            row.update(legal_status="REPORTED", export_legal_status="RECORDED", fact_type="EVENT",
                       source_type="NEUTRAL", attribution=None)
    if any(row[k] != value for k, value in before.items()):
        review["corrections"].append({"fact_id": key, "original": before,
                                      "updated": {k: row[k] for k in before}})


def review_chunk(case, graph, quotes, review):
    """No second-model veto. Never discard a chunk's facts on semantic warnings."""
    names = {r["entity_id"]: r["name"] for r in graph["entities"]}
    names.update({old: names[new] for old, new in review["temporary_ids"]["entities"].items()})
    counts = Counter()
    passages = list(quotes.values())
    positions = {q["start_char"]: i for i, q in enumerate(passages)}
    for row in graph["facts"]:
        row["description"] = v18._clean(row["description"], names)
        # A date on a line of its own or a broken sentence cannot prove the whole event.
        # Add only a continuous, same-page continuation, retaining both original offsets.
        if len(row["source"]) == 1:
            quote = row["source"][0]
            i = positions.get(quote["start_char"])
            if i is not None:
                for j in (i - 1, i + 1):
                    if not 0 <= j < len(passages):
                        continue
                    left, right = passages[min(i, j)], passages[max(i, j)]
                    if (is_continuation(case, left, right)
                            and (_terms(row["description"]) & _terms(passages[j]["evidence_text"])
                                 or set(re.findall(r"\b\d{4}\b", row["description"]))
                                 & set(re.findall(r"\b\d{4}\b", passages[j]["evidence_text"])))):
                        combine_sources(row, {"source": [passages[j]]})
                        review["corrections"].append({"fact_id": row["fact_id"], "joined_line": passages[j]["source_line"]})
                        break
        _audit_fact(row, review)
        counts.update({q["start_char"] for q in row["source"]})
    for key, q in quotes.items():
        if counts[q["start_char"]] > 5:
            review["warnings"].append(f"{key}: {counts[q['start_char']]} claims share one passage.")
    for link in graph["fact_relationships"]:
        link["description"] = v18._clean(link["description"], names)
    # A reporter reference does not turn the caption into an authority.
    title = title_key(case.title)
    kept = []
    for citation in graph["citations"]:
        if title and title_key(citation["cited_case_title"]) == title and not re.search(
            r"\b(?:18|19|20)\d{2}\b", citation.get("citation_reference") or ""
        ):
            review["corrections"].append({"excluded_self_citation": citation})
        else:
            kept.append(citation)
    graph["citations"] = kept
    issues = validate_references(graph)
    if issues:
        raise ValueError(issues[0])



def _authority_key(title):
    # Ignore a trailing "et al." only for comparing an explicit treatment to a unique entry.
    text = re.sub(r"\b(?:and others|others|et al|et a|etat)$", "", title_key(title)).strip()
    return re.sub(r"\bv the\b", "v", text)


def _treatments(case, blocks, graph, review):
    rows = graph["citations"]
    if not rows:
        return
    by_key = defaultdict(list)
    for row in rows:
        by_key[_authority_key(row["cited_case_title"])].append(row)
    applied = review["explicit_citation_treatments"] = []
    seen = set()
    for chunk, entries in blocks.items():
        for block_id, b in entries.items():
            if b["start_char"] in seen:
                continue
            seen.add(b["start_char"])
            text = case.text[b["start_char"]:b["end_char"]]
            for m in re.finditer(r"\(([^()\n]{3,150}?\bv(?:s)?\.?\s+[^()\n]{2,110}?),\s*"
                                 r"(followed|distinguished|approved|criticised|relied on)\s*\)", text, re.I):
                candidates = by_key[_authority_key(m[1])]
                if len(candidates) != 1 or text.count(m[0]) != 1:
                    continue
                row = candidates[0]
                if row["citation_treatment"] not in {"REFERRED_TO", "OTHER"}:
                    continue
                quote = ground_quote(case, chunk, entries, {"block_id": block_id, "evidence_text": m[0]})
                treatment = m[2].upper().replace(" ", "_")
                applied.append({"case": row["cited_case_title"], "treatment": treatment, "source": quote})
                row.update(citation_treatment=treatment, evidence_text=quote["evidence_text"])
                combine_sources(row, {"source": [quote]})


def prepare_merge(case, blocks, graph, registry, review):
    """Only the deciding judge's own reasons and orders should get an opinion-author link."""
    judicial = []
    for row in graph["facts"]:
        if row["source_type"] != "COURT_FINDING":
            continue
        evidence = " ".join(q["evidence_text"] for q in row["source"])
        if OPINION.search(evidence) or (row["export_legal_status"] == "ORDERED" and ORDER.search(evidence)):
            judicial.append(row)
    view = {**graph, "facts": judicial}
    v18.attach_authors(case, blocks, view, registry, review)
    v18.consolidate_citations(graph)
    _treatments(case, blocks, graph, review)
    # Leave compound claims for manual review if they differ in conditions or actors.
    review["possible_fact_overlaps"] = []
    seen = defaultdict(list)
    for row in graph["facts"]:
        words = _terms(row["description"])
        if len(words) < 4:
            continue
        scope = (row["source_type"], row["polarity"], v18.authors(row))
        for other, terms in seen[scope]:
            if words != terms and len(words & terms) >= .85 * min(len(words), len(terms)):
                review["possible_fact_overlaps"].append([other, row["fact_id"]])
        seen[scope].append((row["fact_id"], words))


def entity_key(row, fallback):
    """Join punctuation variants of named places without conflating numbered litigants."""
    name = title_key(row["name"])
    kind = row["canonical_entity_type"]
    if kind in {"LOCATION", "ORGANIZATION", "GOVERNMENT_BODY"} and len(name.split()) >= 2:
        if name.endswith((" farm", " estate", " village", " district", " school", " council", " bank")):
            return "named place", kind, name.replace(" ", "")
    if kind == "PERSON" and re.fullmatch(r"(?:the )?(?:applicant|petitioner|respondent)s?", name):
        if APPLICATION.search(row["description"]):
            return None
    return fallback


def fact_key(row, signature, spans, meaning):
    """Keep separate application numbers and actors even when descriptions coincide."""
    numbers = tuple(sorted({n for q in row["source"] for n in APPLICATION.findall(q["evidence_text"])}))
    text = normalized(row["description"])
    if row["source_type"] == "NEUTRAL" and len(text.split()) >= 5 and meaning[0] != "receipt":
        text = re.sub(r"^(?:the )?(petitioner|appellant|applicant|respondent) ", r"\1 ", text)
        text = re.sub(r"\b(?:on or about|about)\b", "approximately", text)
        actors = tuple(sorted({p["entity_id"] for p in row["participants"]}))
        return ("event", numbers, spans, actors, row["polarity"], row["export_legal_status"],
                normalized(row["attribution"]), text.rstrip(" ."))
    return numbers, signature


def remap_overlaps(review, remap):
    pairs = set()
    for a, b in review["possible_fact_overlaps"]:
        if remap[a] != remap[b]:
            pairs.add(tuple(sorted((remap[a], remap[b]))))
    review["possible_fact_overlaps"] = sorted(pairs)
    known = {tuple(sorted(row["fact_ids"])) for row in review["fact_duplicate_candidates"]}
    for pair in sorted(pairs - known):
        review["fact_duplicate_candidates"].append({
            "fact_ids": list(pair), "reason": "Shared content. Compare qualifiers before combining."
        })


def _terms(text):
    return {word[:6] for word in re.findall(r"\b[a-z]{4,}\b", normalized(text)) if word not in {
        "from", "their", "they", "this", "that", "which", "were", "with", "have", "been",
        "court", "found", "held", "judge", "petitioner", "petitioners", "respondent", "respondents",
        "submitted", "stated", "counsel", "alleged", "allegation", "said", "applicant",
    }}


def relationship_issue(link, facts):
    a, b = (facts[link[k]] for k in ("source_fact_id", "target_fact_id"))
    label = link["raw_relationship"]
    left, right = a["description"], b["description"]
    first, second = _terms(left), _terms(right)
    if label in {"SUPPORTS", "OPPOSED_BY", "CONTRADICTS"}:
        one, two = set(APPLICATION.findall(left)), set(APPLICATION.findall(right))
        if one and two and one.isdisjoint(two):
            return "Different numbered proceedings. Verify the proposed connection."
    if label == "SUPPORTS":
        if re.search(r"\b(?:relied on|invoked|cited|relied upon)\b", left, re.I) and re.search(
            r"\b(?:provides|guarantees|reads|states that)\b", right, re.I
        ):
            return "Reliance on a provision does not establish its text. Check direction."
        shared = first & second
        evidence = " ".join(q["evidence_text"] for q in link["source"])
        reason = re.search(r"\b(?:because|therefore|hence|accordingly|consequently|for these reasons|"
                           r"in the circumstances|on this ground|it follows)\b", evidence, re.I)
        if not shared and not reason and not ORDER.search(right):
            return "No shared subject or stated inference between the proposed premise and conclusion."
        if (a["source_type"] == b["source_type"] and a["source_type"] != "COURT_FINDING" and not reason
                and len(shared) < 2):
            return "Check for two parallel allegations, events or examples."
    if label in {"OPPOSED_BY", "CONTRADICTS"} and first.isdisjoint(second):
        return "Verify that the opposing statements concern the same issue."
    return None


def explicit_connections(facts):
    """Recover a uniquely stated judicial consequence across adjacent passages or chunks."""
    endings = defaultdict(list)
    for row in facts.values():
        if row["source_type"] == "COURT_FINDING":
            for quote in row["source"]:
                endings[quote["end_char"]].append((row, quote))
    for target in facts.values():
        if target["source_type"] != "COURT_FINDING" or not ORDER.search(target["description"]):
            continue
        for end in target["source"]:
            if not (ORDER.search(end["evidence_text"]) and re.search(
                r"\b(?:therefore|accordingly|consequently|for (?:those|these) reasons|"
                r"in the circumstances|on that ground)\b", end["evidence_text"], re.I
            )):
                continue
            candidates = [(row, q) for gap in range(1, 6) for row, q in endings.get(end["start_char"] - gap, [])
                          if row is not target and not ORDER.search(row["description"])
                          and row["polarity"] != "UNCERTAIN" and not v18.HEADING.fullmatch(q["evidence_text"])]
            if len(candidates) != 1:
                continue
            premise, start = candidates[0]
            if not (_terms(premise["description"]) & _terms(start["evidence_text"])):
                continue
            yield "explicit_order", {
                "source_fact_id": premise["fact_id"], "target_fact_id": target["fact_id"],
                "raw_relationship": "SUPPORTS", "canonical_relationship": "RELATES_TO",
                "description": "The court states this order as a consequence of its preceding finding.",
                "source": [end, start],
            }


def is_continuation(case, left, right):
    return (left["page"] == right["page"] and left["source_line"] + 1 == right["source_line"]
            and left["chunk_id"] == right["chunk_id"] and left["end_char"] <= right["start_char"]
            and not left["evidence_text"].endswith((".", "!", "?", ":"))
            and right["evidence_text"][:1].islower()
            and not case.text[left["end_char"]:right["start_char"]].strip())


def export_view(case, graph):
    """Include a cited line break in one verbatim excerpt if a sentence crosses two blocks."""
    view = v18.export_view(case, graph)
    for key in ("facts", "fact_relationships"):
        for i, row in enumerate(view[key]):
            if len(row["source"]) != 2:
                continue
            left, right = sorted(row["source"], key=lambda q: q["start_char"])
            if not is_continuation(case, left, right):
                continue
            excerpt = case.text[left["start_char"]:right["end_char"]]
            view[key][i] = dict(row, source=[dict(left, evidence_text=excerpt, end_char=right["end_char"])])
    return view
