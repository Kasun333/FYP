"""Find cited cases that are printed in a judgment, without a model.

Many law reports print a numbered list of cited cases before the judgment. A small model often skips part of it.
The list is read first. After that, any "A v. B" in the judgment that is followed by a report reference is added.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .chunking import PAGE_MARKER
from .citation_ids import SAME_NAME, REPORTS, case_name, has_reference, name_score, report_id

# The heading can be split over lines, or follow the last sentence of the headnote.
HEADING = re.compile(r"(?:^|(?<=[.:;)\]])[ \t]+)\W*(?:list of )?(?:cases?|authorit(?:y|ies)|judge?ments?)\s+(?:refer+ed(?:\s+to)?|cited)\b"
                     r"[ \t]*(?:[:.;-]|(?=\r?\n)|(?=\())", re.I | re.M)
LIST_END = re.compile(r"\W*(?:(?:APPLICATION|APPEAL|PETITION|APPLICATIONS)\b(?!\s+No)|cur\W*a[dv]|(?:January|February|March|April|"
                      r"May|June|July|August|September|October|November|December)\b)", re.I)
SEPARATOR = re.compile(r"\s(?:v|vs|versus)\b\s*\.?\s*(?=\S)|(?<=[a-z])v\.\s(?=[A-Z])", re.I)
# Inside the list, scans also print the "v." as u. y, b. or v:
LIST_SEPARATOR = re.compile(r"\s[vVuyb]\s?['’]?[.,:;]+\s*(?=\S)|\s(?:v|V|vs|Vs|versus|u)\s+(?=[A-Z])|(?<=\w)[vVu]\.\s(?=[A-Z])")
NUMBER_FIRST = re.compile(r"\s*(?:\(\s*\d{1,3}\s*\)|\d{1,3}\s*[.)](?!\d))\s*")
INNER_NUMBER = re.compile(r"\s\(?\s?(?P<number>\d{1,3})\s?[.)](?=\s+[A-Z(\"']|\s*$)")
COUNSEL = re.compile(r"(?<=[\d)\].])\s+(?=[A-Z][^\d]*\b(?:with|for)\b(?!\s+(?:No|Application)))")
MINUTES = re.compile(r"\b(?:S\.?\s?C\.?|SCFR|C\.?\s?A\.?)\b.*\d", re.I)
LEAD_IN = re.compile(r"^(?:(?:In|Thus|Accordingly|See|Cf\.?|Also|And|The|But|cases? of|decisions? (?:in|of)|judgments? in|per|[Vv]ide|also|see|in|of|the)\s+)+"
                     r"(?=[A-Z].*\s[vV])")
SPLIT_NUMBERS = (  # Scans put spaces inside numbers: "(1 980)", "(19 79)", "1 70 U.S. 189" and "NLR 45 7".
    (re.compile(r"(?<!\d)([12]) ([089]\d\d)(?!\d)"), r"\1\2"),
    (re.compile(r"(?<![\d/.])(1[89]|20) (\d\d)(?![\d/])"), r"\1\2"),
    (re.compile(r"(?<![\d/.])(1[89]\d|20\d) (\d)(?![\d/])"), r"\1\2"),
    (re.compile(r"(?<![\d(])(\d{1,2}) (\d{1,2})(?=\s*(?:U\.?\s?S|N\.?\s?L\.?\s?R|C\.?\s?L\.?\s?R)\b)"), r"\1\2"),
    (re.compile(r"(?<=[A-Za-z.)] )(\d) (\d{1,2})(?=\s*(?:[.,;)(]|$))"), r"\1\2"),
    (re.compile(r"(?<=[A-Za-z.)] )(\d\d) (\d)(?=\s*(?:[.,;)(]|$))"), r"\1\2"),
    (re.compile(r"(?<=[A-Za-z.)] )(\d) (\d) (\d)(?=\s*(?:[.,;)(]|$))"), r"\1\2\3"),
)
# A word of a party name, but not the start of a reference such as AIR 1958 or SC FR 50/2015.
PARTY = r"(?!(?:A\.?\s?I\.?\s?R|S\.?\s?C|SCFR|SC/FR)\b[\s./(\[]*(?:\d|F\.?\s?R|S\.?\s?P|Appl|No))(?:[A-Z][\w.'’&-]*|of|the|and|for|de|et|al\.?|&|\((?!Spl|FR|F\.|SC)[A-Za-z][\w .]*\))"
IN_TEXT = re.compile(rf"(?P<name>[A-Z][\w.'’&-]*(?:,?\s{PARTY}){{0,9}}\s(?:v|vs|V|Vs|versus)\b\.?\s?[A-Z][\w.'’&-]*(?:,?\s{PARTY}){{0,11}})"
                     r"(?P<reference>[\s,:;-]*[\[(]?(?:\d|A\.?\s?I\.?\s?R|S\.?\s?C\.?|SCFR)[^;]{3,130})")
# citation_ids.py looks these up in the catalogue, so they are not in its REPORTS.
SRI_LR = re.compile(r"(?:[\[(]?\d{4}(?:\s?[-/]\s?\d{2,4})*[\])]?[\s,]*(?:Vol\.?\s*)?[\[(]?\d{1,2}[\])]?[\s,]*)(?:Sri\W{0,2}L(?:anka)?|S\W{0,2}L)"
                    r"\W{0,2}(?:L(?:aw)?\W{0,2})?R(?:eports?)?\b[\s.,]*(?:(?:at|pp?|page)\b[\s.]*)?\d{1,4}", re.I)
DATE = r"(?:\d{1,2}\s?[./-]\s?\d{1,2}\s?[./-]\s?\d{2,4}|\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?[A-Z][a-z]+,?\s+\d{4})"
DECIDED = re.compile(rf"(?:Minutes?|Mins?|S\.?\s?C\.?\s?M)\b\.?[\s:,]*(?:of|dated|on)?[\s:,]*(?:the\s)?{DATE}", re.I)
APPLICATION_NUMBER = re.compile(r"\d+(?:\s?[-,&]\s?\d+)*\s*(?:/|of)\s*\d{2,4}", re.I)
LONGEST = 260


@dataclass(frozen=True)
class Printed:
    title: str
    start: int  # The quote is one line of the judgment, so it can be found again exactly.
    end: int
    listed: bool


def join_numbers(text: str) -> str:
    for pattern, replacement in SPLIT_NUMBERS:
        text = pattern.sub(replacement, text)
    return text


def known_reference(text: str) -> bool:
    """True for a law report page or a Supreme Court application number with its year."""
    return bool(report_id(text) or SRI_LR.search(text) or (MINUTES.search(text) and re.search(r"\d+\s*(?:/|of)\s*\d{2}", text)))


def tidy(title: str) -> str:
    return COUNSEL.split(" ".join(title.split()))[0].strip(" ,;:.-")


def lines_of(text: str):
    position = 0
    for line in text.splitlines(keepends=True):
        yield position, line.rstrip("\r\n")
        position += len(line)


def split_entries(start: int, line: str, previous: int) -> list[tuple[int, str, int]]:
    """Split a line of the list at its numbers, which can also come at the end or in the middle of a line."""
    pieces, position, number = [], 0, 0
    first = NUMBER_FIRST.match(line)
    if first:
        number, position = int(re.search(r"\d+", first[0])[0]), first.end()
    last = number or previous
    for match in INNER_NUMBER.finditer(line, position):
        if int(match["number"]) == last + 1:
            pieces.append((start + position, line[position:match.start()], number))
            number, position = last + 1, match.end()
            last = number
    return [*pieces, (start + position, line[position:], number)]


def listed_cases(text: str) -> list[Printed]:
    """Read the list under its heading. Without a heading, a numbered list can also be the parties and their addresses,
    so then most entries must have both "A v. B" and a known reference."""
    headings = list(HEADING.finditer(text))
    for heading in headings:
        found = read_list(text, heading)
        # A sentence can also end in "the cases cited."
        if any(known_reference(case.title) for case in found[:6]):
            return found
    found = read_list(text, None)
    clear = [case for case in found if SEPARATOR.search(case.title) and known_reference(case.title)]
    return found if len(clear) > len(found) / 2 else clear


def read_list(text: str, heading: re.Match | None) -> list[Printed]:
    lines = [(start, line) for start, line in lines_of(text) if line.strip() and not PAGE_MARKER.fullmatch(line.strip())]
    if heading:
        lines = [(max(start, heading.end()), line[max(0, heading.end() - start):]) for start, line in lines
                 if start + len(line) > heading.end()]
        first = 0
    else:  # Some reports print the numbered list without a heading.
        first = next((i for i, (_, line) in enumerate(lines[:400]) if NUMBER_FIRST.match(line)
                      and SEPARATOR.search(line) and len(line) < LONGEST and known_reference(line)), None)
        if first is None:
            return []

    entries: list[list[tuple[int, str]]] = [[]]
    previous = 0  # The last list number. "NLR 45 7." ends in a page, but "SCM 18.12.91. 7." ends in the next number.
    for start, line in lines[first:]:
        if LIST_END.match(line) and any(entries):
            break
        for offset, content, number in split_entries(start, line, previous):
            current = " ".join(part for _, part in entries[-1])
            if current and (number or (LIST_SEPARATOR.search(content)
                                       and (LIST_SEPARATOR.search(current) or has_reference(current)))
                            or (report_id(content) and report_id(current))):
                entries.append([])
            previous = number or previous
            if content.strip():
                entries[-1].append((offset, content))
        if len(line) > 400:  # The judgment itself has started.
            break

    found = []
    for parts in entries:
        title = join_numbers(tidy(" ".join(part for _, part in parts)))
        title = LIST_SEPARATOR.sub(" v. ", title, count=1)
        # Everything in the list is a cited case, also "Gallagher's case 366 U.S. 517". Skip fragments and stray text.
        if not 6 < len(title) <= LONGEST or not re.match(r"\W*(?:[A-Z]|\w+ v\. )", title) or not re.search(r"[A-Za-z]{3}", title):
            continue
        if not re.search(r"\d{2}", title) or not (SEPARATOR.search(title) or report_id(title) or has_reference(title)):
            continue
        start, quote = next(((s, p) for s, p in parts if LIST_SEPARATOR.search(p)), parts[0])
        quote = COUNSEL.split(quote)[0].rstrip()
        start += len(quote) - len(quote.lstrip())
        found.append(Printed(title, start, start + len(quote.lstrip()), True))
    return found


def end_of_reference(reference: str) -> int:
    """Cut the sentence that continues after a reference in the text."""
    opening = re.match(r"[\s,:;-]*([\[(])(?!\s?\d{4}\s?[\])])", reference)
    if opening:
        depth = 0
        for index, character in enumerate(reference):
            depth += (character in "[(") - (character in "])")
            if depth == 0 and character in "])":
                return index + 1
    ends = [match.end() for _, pattern in REPORTS if (match := pattern.search(reference))]
    ends += [match.end() for pattern in (SRI_LR, APPLICATION_NUMBER) if (match := pattern.search(reference))]
    if not ends:
        return len(reference)
    # "SC FR 273/2018, SC Minutes of 18.04.2019" is one reference.
    decided = DECIDED.search(reference)
    return decided.end() if decided and decided.start() - min(ends) < 25 else min(ends)


def matches_in(line: str):
    """Continue the search right after each reference, because the next case can follow it directly."""
    position = 0
    while match := IN_TEXT.search(line, position):
        yield match
        position = match.end("name") + max(1, end_of_reference(match["reference"]))


def cases_in_text(text: str) -> list[Printed]:
    found = []
    for start, line in lines_of(text):
        for match in matches_in(line):
            reference = match["reference"][:end_of_reference(match["reference"])]
            if known_reference(reference):
                title = LEAD_IN.sub("", join_numbers(tidy(match["name"] + reference)))
                found.append(Printed(title, start + match.start(), start + match.end("name"), False))
    return found


def printed_cases(text: str, own_title: str) -> list[Printed]:
    """List each printed case once and leave out the judgment's own title."""
    kept: list[Printed] = []
    for case in [*listed_cases(text), *cases_in_text(text)]:
        name, identity = case_name(case.title), report_id(case.title)
        if not case.listed and name_score(name, own_title) >= SAME_NAME:
            continue
        if any((identity and identity == report_id(other.title)) or name_score(name, case_name(other.title)) >= SAME_NAME
               for other in kept if not (case.listed and other.listed)):
            continue
        kept.append(case)
    return kept
