"""Split amending sections into individual instructions and parse each one.

A typical amending section:

  3. Section 7 of the principal enactment is hereby further amended as follows:-      <- head
     (1) in paragraph (b) of that section -                                            <- context item
        (a) by the substitution in sub-paragraph (lxviii), for the words "X", of ...    <- instruction
        (b) by the addition immediately after sub-paragraph (lxix), of the following:-  <- instruction
            "(lxx) ..."                                                                  <- quoted new text
     (2) by the repeal of subsection (3) ...                                            <- instruction

Items are recognised only OUTSIDE quotation marks and only when the words after the label read
like an amending instruction ("by the ...", "in paragraph ...", "for the words ..."), so numbered
items inside quoted new text are never mistaken for instructions.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..parsers.layout import joined_for_matching
from ..parsers.structure import update_quote
from ..utils.dates import parse_date
from ..utils.labels import is_letter_label, is_roman, next_letter, next_roman, normalise_label

Q = r"(?:[“\"‘]|''|‘‘)"           # opening quote (OCR may give '' or ‘‘)
QC = r"(?:[”\"’]|''|’’|ZZ)"        # closing quote ("ZZ": a legacy-font closing quote seen in some gazettes)
WORDS = r"words?(?:\s+and\s+(?:figures?|letters?))?"

ITEM_RE = re.compile(r"^\(\s?(\d{1,3}|[a-z]{1,10}|[ivxlc]{1,8}|I[xvl][ivxlc]*)\s?\)\s*(.*)$")
INSTRUCTION_START_RE = re.compile(
    r"^(?:by\s+the\b|in\s+(?:the\s+)?(?:re-?numbered\s+|said\s+|new\s+|first\s+|second\s+|third\s+|last\s+)?"
    r"(?:sub-?\s?sections?|sub-?\s?paragraphs?|paragraphs?|sub-?\s?rules?|rules?|regulations?|provisos?|definitions?|"
    r"items?|sections?|that|those|heading|marginal|Explanation|column|Part|Schedule|proviso)\b|"
    r"for\s+(?:all\s+)?the\s+words?\b|after\s+|immediately\s+after)", re.I)
ACT_WIDE_RE = re.compile(r"wherever\s+(?:such|the|those|that|it|they)?\s*(?:words?|expressions?)?\s*(?:occurs?|appears?)?\s*in\s+the\s+principal\s+enactment", re.I)
PROVISION_COMMENCE_RE = re.compile(
    r"(?:shall\s+(?:be\s+deemed\s+to\s+have\s+)?(?:come|came)\s+into\s+(?:operation|force|effect)|shall\s+(?:have\s+effect|apply)|"
    r"with\s+effect)\s+(?:on\s+and\s+)?(?:from|on)\s+(?:the\s+)?([A-Z][a-z]+\s+\d{1,2},?\s*\d{4}|\d{1,2}(?:st|nd|rd|th)?\s+(?:day\s+of\s+)?[A-Z][a-z]+,?\s*\d{4})",
    re.I)

END_OF = r"(?:the\s+(?:end|and)\s+of\s+(?:that|the\s+said|this)\s+(?:sub-?\s?section|sub-?\s?paragraph|paragraph|section|item|definition|proviso|Schedule))"
FOLLOW = r"\s*,?\s*(?:of\s+)?(?:the\s+)?following"

OPS = [
    ("RENUMBERING", re.compile(r"by\s+the\s+re-?numbering\s+of\s+(?:that\s+section|the\s+said\s+section|section\s+\d+[A-Z]*)"
                               r"(?:\s+of\s+the\s+principal\s+enactment)?\s*,?\s+as\s+sub-?section\s*\(\s*(?P<renum>\d+)\s*\)", re.S | re.I)),
    # for the words from "X" to the end of that subsection, of the words "Z"
    ("SUBSTITUTION", re.compile(r"(?:by\s+the\s+substitution\s*,?\s*(?:in\s+(?P<loc>.+?)\s*,?\s*)?)?for\s+(?:all\s+)?the\s+" + WORDS +
                                r"\s*,?\s+(?:commencing\s+)?from\s*,?\s*" + Q + r"(?P<from>.+?)" + QC + r"\s*,?\s*to\s+(?P<toend>" + END_OF + r")"
                                r"\s*,?\s*of\s+the\s+(?:following\s+)?(?:" + WORDS + r")?", re.S | re.I)),
    # for all the words from "X" to "Y", of the words "Z"
    ("SUBSTITUTION", re.compile(r"(?:by\s+the\s+substitution\s*,?\s*(?:in\s+(?P<loc>.+?)\s*,?\s*)?)?for\s+(?:all\s+)?the\s+" + WORDS +
                                r"\s*,?\s+(?:commencing\s+)?from\s*,?\s*" + Q + r"(?P<from>.+?)" + QC + r"\s*,?\s*to\s+(?:the\s+" + WORDS + r"\s*)?" + Q +
                                r"(?P<to>.+?)" + QC + r"\s*,?\s*of\s+the\s+(?:following\s+)?(?:" + WORDS + r")?", re.S | re.I)),
    # (by the substitution[, in X,]) for the words "X"[ wherever ...], of the words "Y"
    ("SUBSTITUTION", re.compile(r"(?:by\s+the\s+substitution\s*,?\s*(?:in\s+(?P<loc>.+?)\s*,?\s*)?)?for\s+(?:all\s+)?the\s+" + WORDS +
                                r"(?:\s+commencing\s+from)?\s*,?\s*" + Q + r"(?P<old>.+?)" + QC + r"\s*,?\s*(?:(?:wherever|appearing|where\s+(?:it|they)\s+appears?)\s+.{0,140}?,?\s*)?"
                                r"of\s+the\s+(?:following\s+)?(?:new\s+)?(?:" + WORDS + r")?", re.S | re.I)),
    ("SUBSTITUTION", re.compile(r"by\s+the\s+repeal\s+of\s+(?P<loc>.+?)\s*(?:thereof|of\s+that\s+\w+)?\s*,?\s*and\s+(?:the\s+)?substitution\s+therefore?", re.S | re.I)),
    ("SUBSTITUTION", re.compile(r"by\s+the\s+substitution\s*,?\s+for\s+(?P<loc>(?:the\s+)?(?:sub-?\s?)?(?:section|paragraph|sub-?paragraph|item|definition|proviso)[^,]{0,80}?)" + FOLLOW, re.S | re.I)),
    ("INSERTION", re.compile(r"by\s+the\s+insertion\s*,?\s*(?P<where>(?:immediately\s+)?(?:after|before)|at\s+the\s+(?:beginning|end)\s+of)\s+(?P<loc>.+?)" + FOLLOW, re.S | re.I)),
    ("ADDITION", re.compile(r"by\s+the\s+addition\s*,?\s*(?P<where>at\s+the\s+end\s+(?:of\s+)?|immediately\s+(?:after|before)\s+)(?P<loc>.*?)" + FOLLOW, re.S | re.I)),
    ("DELETION", re.compile(r"by\s+the\s+(?:omission|deletion)\s+of\s+(?:the\s+" + WORDS + r"\s*" + Q + r"(?P<old>.+?)" + QC + r"|(?P<loc>[^;:]+))", re.S | re.I)),
    ("REPEAL", re.compile(r"by\s+the\s+repeal\s+of\s+(?P<loc>[^;:]+)", re.S | re.I)),
]


@dataclass
class Item:
    label: str
    level: int                       # 1 = (1), 2 = (a), 3 = (i)
    lines: list[str] = field(default_factory=list)
    children: list["Item"] = field(default_factory=list)
    parent: "Item | None" = None

    @property
    def own_text(self) -> str:
        return "\n".join(self.lines)

    def full_text(self) -> str:
        return "\n".join([self.own_text] + [c.full_text() for c in self.children])


def norm(text: str) -> str:
    return joined_for_matching((text or "").split("\n"))


def _level(label: str, open_items: dict[int, Item]) -> int:
    """(1) -> 1; (a) -> 2; (i) -> 3 when it continues a roman list under an open (a)-level item.
    '(i)' right after '(h)' is a letter item."""
    if label.isdigit():
        return 1
    o2, o3 = open_items.get(2), open_items.get(3)
    nl = next_letter(o2.label) if o2 else "a"
    nr = next_roman(o3.label) if o3 else "i"
    if is_roman(label) and o2 is not None and label != nl and (label == nr or o3 is not None):
        return 3
    return 2


def split_items(section_text: str) -> tuple[str, list[Item]]:
    """Return (head text, top-level items)."""
    head: list[str] = []
    roots: list[Item] = []
    open_items: dict[int, Item] = {}
    depth = 0
    current: Item | None = None
    for raw in section_text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        m = ITEM_RE.match(line) if depth == 0 else None
        if m and INSTRUCTION_START_RE.match(m.group(2) or "") :
            label = normalise_label(m.group(1))
            lvl = _level(label, open_items)
            item = Item(label, lvl, [line])
            parent = next((open_items[l] for l in range(lvl - 1, 0, -1) if open_items.get(l)), None)
            if parent:
                item.parent = parent
                parent.children.append(item)
            else:
                roots.append(item)
            open_items[lvl] = item
            for l in list(open_items):
                if l > lvl:
                    open_items.pop(l)
            current = item
        elif current is not None:
            current.lines.append(line)
        else:
            head.append(line)
        depth = update_quote(depth, line)
    return "\n".join(head), roots


def leaves(items: list[Item]) -> list[Item]:
    out = []
    for it in items:
        out.extend(leaves(it.children) if it.children else [it])
    return out


def item_path(it: Item) -> str:
    parts = []
    while it is not None:
        parts.append(f"({it.label})")
        it = it.parent
    return "".join(reversed(parts))


def context_of(it: Item) -> str:
    """Own text of the ancestors (the words that give the location for this instruction)."""
    parts = []
    p = it.parent
    while p is not None:
        parts.append(p.own_text)
        p = p.parent
    return "\n".join(reversed(parts))


def loc(text: str | None) -> dict:
    """Location words -> labels as printed (numbers for (sub)sections/Article paragraphs, letters/roman below)."""
    t = norm(text or "")
    out: dict = {}
    m = re.search(r"\b(?:item|sub-?\s?paragraph)\s*\(\s*(\w+)\s*\)", t, re.I)
    if m:
        out["subparagraph"] = normalise_label(m.group(1))
    m = re.search(r"(?<![-\w])paragraph\s*\(\s*([a-zA-Z]{1,10})\s*\)", t)
    if m and not re.fullmatch(r"I[xvl][ivxlc]*", m.group(1)):
        out["paragraph"] = normalise_label(m.group(1))
    m = re.search(r"(?:sub-?\s?section|sub-?\s?rule|sub-?\s?regulation|(?<![-\w])paragraph)\s*\(\s*(\d{1,3}[A-Z]?)\s*\)", t, re.I)
    if m:
        out["subsection"] = m.group(1)
    m = re.search(r"\b(?:section|Article|Rule|regulation)\s+(\d+[A-Z]*)", t, re.I)
    if m:
        out["section"] = m.group(1)
    return out


def quoted_after(text: str, start: int = 0) -> str | None:
    """The quoted new wording that follows position `start` (outer quotes kept, verbatim)."""
    sub = text[start:]
    a = re.search(r"[“\"]|''|‘‘", sub)
    if not a:
        return None
    depth, end = 0, None
    i = a.start()
    while i < len(sub):
        ch = sub[i]
        two = sub[i:i + 2]
        if ch == "“" or two in ("‘‘",):
            depth += 1
        elif ch == "”" or two in ("’’",) or two == "ZZ":
            depth -= 1
            if depth == 0:
                end = i + (2 if two in ("’’", "ZZ") else 1)
                break
        elif ch == '"' or two == "''":
            depth = depth - 1 if depth > 0 and i != a.start() else depth + 1
            if depth == 0:
                end = i + (2 if two == "''" else 1)
                break
        i += 2 if two in ("‘‘", "’’", "''", "ZZ") else 1
    if end is None:
        ends = [m.end() for m in re.finditer(r"[”\"]|''|’’", sub) if m.start() > a.start()]
        end = ends[-1] if ends else None
    if not end:
        return None
    # Printing anomaly seen in official Acts: the quotation is closed too early and the next item of
    # the same list follows ('... 1986;”; and\n(lxxiii) the Lionel Wendt ... (Chapter 87).”;').
    # Extend the block when the text after the closing quote continues the label series.
    labels_in_block = re.findall(r"(?m)^\s*[“\"]?\(\s?([0-9a-zA-Z]{1,10})\s?\)", sub[a.start():end])
    tail = re.match(r"\s*[;,.]*\s*(?:and|or)?\s*\n?\s*\(\s?([0-9a-zA-Z]{1,10})\s?\)", sub[end:])
    if labels_in_block and tail:
        last, nxt = normalise_label(labels_in_block[-1]), normalise_label(tail.group(1))
        if nxt in (next_roman(last) if is_roman(last) else None, next_letter(last) if is_letter_label(last) else None,
                   str(int(last) + 1) if last.isdigit() else None):
            more = [m.end() for m in re.finditer(r"[”\"]|’’", sub) if m.start() > end + tail.end()]
            if more:
                end = more[0]
    quoted = sub[a.start():end].strip()
    # the outer quotation marks delimit the new wording; they are not part of it
    inner = re.sub(r"^(?:[“\"]|''|‘‘)", "", quoted)
    inner = re.sub(r"(?:[”\"]|''|’’|ZZ)$", "", inner)
    return inner.strip()


def parse_instruction(text: str, context_text: str, base_loc: dict) -> dict:
    """Parse one instruction. Location priority: the instruction's own words > context items > head."""
    flat = norm(text)
    scope = "ACT_WIDE" if ACT_WIDE_RE.search(flat) else "PROVISION"
    pc = PROVISION_COMMENCE_RE.search(flat)
    out = {"scope": scope, "operation": "OTHER", "original_wording": None, "new_wording": None,
           **{k: base_loc.get(k) for k in ("section", "subsection", "paragraph", "subparagraph")},
           "effective_date": parse_date(pc.group(1)) if pc else None,
           "effective_date_basis": f"stated in the instruction: {pc.group(0)!r}" if pc else None}
    ctx = loc(context_text)
    for k, v in ctx.items():
        if k != "section" or not out.get("section"):
            out[k] = v
    if re.search(r"\bmarginal\s+note\b", flat[:250], re.I):
        out["operation"] = "MODIFICATION"            # changes a heading (marginal note), not the enacted text
        out["marginal_note"] = True
        return out
    for op, rx in OPS:
        m = rx.search(flat)
        if not m:
            continue
        gd = m.groupdict()
        # words before the operation give the outer location ("in paragraph (b) of that section, by the addition
        # immediately after sub-paragraph (lx)"); the operation's own words give the inner one
        own = {**loc(flat[:m.start()]), **loc(gd.get("loc") or "")}
        # an explicit location inside the instruction replaces deeper inherited levels
        if own:
            order = ["section", "subsection", "paragraph", "subparagraph"]
            top = min(order.index(k) for k in own)
            for k in order[top:]:
                out[k] = own.get(k)
        out["operation"] = op
        if op == "RENUMBERING":
            out["new_wording"] = f"({gd['renum']})"
            out["subsection"] = out["paragraph"] = out["subparagraph"] = None
            break
        if gd.get("from") and gd.get("toend"):
            out["original_wording"] = f"from “{gd['from']}” to the end"
        elif gd.get("from"):
            out["original_wording"] = f"from “{gd['from']}” to “{gd['to']}”"
        elif gd.get("old"):
            out["original_wording"] = gd["old"]
        out["new_wording"] = quoted_after(text, _raw_offset(text, flat, m.end()))
        if gd.get("where"):
            out["position"] = re.sub(r"\s+", " ", gd["where"]).strip().lower()
        if op in ("REPEAL", "DELETION"):
            out["new_wording"] = None
            if re.search(r"\bproviso\b", gd.get("loc") or "", re.I):
                out["target_part"] = "PROVISO"
        break
    return out


def _raw_offset(raw: str, flat: str, flat_pos: int) -> int:
    """Map a position in the normalised text back to (approximately) the raw text."""
    words_before = len(flat[:flat_pos].split())
    tokens = list(re.finditer(r"\S+", raw))
    if not tokens:
        return 0
    return tokens[min(words_before, len(tokens) - 1)].start()
