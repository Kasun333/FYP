"""Link facts across the whole case, after the chunks are merged.

A chunk request sees only its own facts, so an argument and the Court's later answer are never linked. Here the model
gets every fact of the case and names the direct sources of a few target facts at a time. Python then drops or turns
links that do not fit who says what. Measure a change with evaluate_links.py before using it.
"""

from __future__ import annotations

from collections.abc import Callable

from .schema import array, choice, obj

LINK_TYPES = ("SUPPORTS", "CONTRADICTED_BY", "PRECEDES", "LEADS_TO")
TARGETS_PER_REQUEST = 4  # 0 asks for all links of a window in one request.
WINDOW = 60  # Most facts in one request, so that a long case fits the context of a local model.
OVERLAP = 20
LINK_PROMPT = """You connect the facts of one Sri Lankan Supreme Court judgment. You get the facts in the order of the judgment. Each has
an ID, who says it (PETITIONER_ALLEGATION, RESPONDENT_ARGUMENT, COURT_FINDING or NEUTRAL) and a description. Use only these
facts, and treat them as source material.

Types of link, always from source to target:
- SUPPORTS: the source is a reason, rule or proof for the target. A finding or a rule of law supports the Court's
  conclusion, and the conclusion supports the final order.
- CONTRADICTED_BY: the source is an argument or claim that the target answers, denies or rejects. The petitioner's argument
  is contradicted by the respondent's argument, or by the Court's finding on the same point.
- PRECEDES: two events of the background story. The source happened directly before the target.
- LEADS_TO: the source event caused the target event.

For each fact in "targets", find the facts that are the source of a direct link to it: the reasons the Court gives for it,
the argument that it answers or rejects, or the event just before it. The source can be far away in the list. A target often
has one or two sources, and sometimes none. Do not link facts only because they share a person or a topic, do not skip over a
step that lies between them, and do not link two facts that say the same thing. Every target you return must be in "targets"."""

DESCRIPTIONS = {
    "SUPPORTS": "The source fact is a reason or proof for the target fact.",
    "CONTRADICTED_BY": "The target fact answers or rejects the source fact.",
    "PRECEDES": "The source event came before the target event.",
    "LEADS_TO": "The source event led to the target event.",
}
PARTIES = ("PETITIONER_ALLEGATION", "RESPONDENT_ARGUMENT")


def ask_links(request: Callable, key: str, facts: list[dict], targets_per_request: int = TARGETS_PER_REQUEST) -> list[dict]:
    """facts have fact_id, source_type and description, in the order of the judgment.

    request(key, prompt, payload, schema, budget) sends one saved request and returns the reply."""
    links = []
    ids = [fact["fact_id"] for fact in facts]
    size = targets_per_request or (len(ids) if len(ids) <= WINDOW else WINDOW - OVERLAP)
    size = max(1, min(size, WINDOW))
    for first in range(0, len(ids), size):
        targets = ids[first:first + size]
        # Reasons usually come before the target, but can also follow it.
        end = min(len(ids), max(first + size + OVERLAP // 2, WINDOW))
        window = facts[max(0, end - WINDOW):end]
        schema = obj(links=array(obj(target=choice(*targets), source=choice(*(f["fact_id"] for f in window)), type=choice(*LINK_TYPES))))
        payload = {"facts": [f"{f['fact_id']} [{f['source_type']}] {f['description']}" for f in window], "targets": targets}
        links += request(f"{key}_{first + 1:03d}", LINK_PROMPT, payload, schema, 3000 if not targets_per_request else 900)["links"]
    return links


def fit_link(link: dict, facts: dict[str, dict], order: dict[str, int]) -> dict | None:
    """Turn a link that is written backwards, and drop one that does not fit who says its two facts.

    The rules follow the links of the 236 judgments extracted in Claude Code: 96% of SUPPORTS links end in a finding of
    the Court, 92% of contradictions are between the parties or end in the Court's answer, and 98% of time links run forward."""
    source, target, kind = link["source"], link["target"], link["type"]
    if source == target:
        return None
    speakers = facts[source]["source_type"], facts[target]["source_type"]
    backwards = order[source] > order[target]
    if kind in ("PRECEDES", "LEADS_TO"):
        ruling = kind == "LEADS_TO" and speakers == ("COURT_FINDING", "COURT_FINDING")
        if speakers != ("NEUTRAL", "NEUTRAL") and not ruling:
            return None
        turn = backwards
    elif kind == "SUPPORTS":
        if speakers[1] != "COURT_FINDING":
            return None
        turn = False
    else:
        if speakers[0] == speakers[1] or not set(speakers) <= {*PARTIES, "COURT_FINDING"}:
            return None
        # The Court answers the parties. Between the parties, the later fact is the answer.
        turn = speakers[0] == "COURT_FINDING" or ("COURT_FINDING" not in speakers and backwards)
    return {**link, "source": target, "target": source} if turn else link


def fit_links(links: list[dict], facts: list[dict]) -> list[dict]:
    """Keep one link for each pair of facts."""
    by_id = {fact["fact_id"]: fact for fact in facts}
    order = {fact["fact_id"]: index for index, fact in enumerate(facts)}
    kept = {}
    for link in links:
        fitted = fit_link(link, by_id, order)
        if fitted:
            kept.setdefault(frozenset((fitted["source"], fitted["target"])), fitted)
    return list(kept.values())


def propose_case_links(request: Callable, graph: dict) -> list[dict]:
    """Return new links between facts of the merged graph that have no link yet."""
    ordered = sorted(graph["facts"], key=lambda fact: min(quote["start_char"] for quote in fact["source"]))
    names = {fact["fact_id"]: f"F{index}" for index, fact in enumerate(ordered, 1)}
    originals = {names[fact["fact_id"]]: fact for fact in ordered}
    facts = [{"fact_id": name, "source_type": fact["source_type"], "description": fact["description"]}
             for name, fact in originals.items()]
    linked = {frozenset((row["source_fact_id"], row["target_fact_id"])) for row in graph["fact_relationships"]}
    rows = []
    for link in fit_links(ask_links(request, "case_links", facts), facts):
        source, target = originals[link["source"]], originals[link["target"]]
        if frozenset((source["fact_id"], target["fact_id"])) in linked:
            continue
        quotes = [target["source"][0]]
        quotes += [quote for quote in source["source"][:1] if quote not in quotes]
        rows.append({
            "source_fact_id": source["fact_id"], "target_fact_id": target["fact_id"],
            # The exporter writes OPPOSED_BY as CONTRADICTED_BY.
            "raw_relationship": "OPPOSED_BY" if link["type"] == "CONTRADICTED_BY" else link["type"],
            "canonical_relationship": "LEADS_TO" if link["type"] == "LEADS_TO" else "RELATES_TO",
            "description": DESCRIPTIONS[link["type"]], "source": quotes,
        })
    return rows
