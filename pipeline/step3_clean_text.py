"""Step 3 - Clean and normalise each case's text (keeping provenance back to PDF pages).

Input : dataset/manifest.csv, dataset/pages.jsonl, dataset/extraction_report.csv (Steps 1-2)
Output: dataset/cases_clean.jsonl     one record per included case (cleaned text + page map)
        dataset/clean_report.csv      one row per case (what was removed / repaired)
        dataset/text_clean/<case_id>.txt   readable copy with [page N | printed P] markers

The raw text is never overwritten: dataset/pages.jsonl keeps it. Cleaning is deliberately
conservative - names, dates, case numbers, statute references and citations are left alone.

What is done, in order
  1. Running headers  : '285 / Sri Lanka Law Reports / (1986) 2 Sri L.R.', 'CA Aron Fernando v.
                        Buddhadasa (De Alwis, J.) 287', '2014/V1-SRI-LR-128', page-number lines,
                        and the website line 'To access the original judgement, visit: LankaLaw'.
  2. Case boundaries  : some PDFs begin with the end of the previous case and/or end with the
                        start of the next one. Each case starts with a title block
                        (PARTY / v. / PARTY / COURT OF APPEAL / judges). Text before this case's
                        title block is cut; the next case's title block - when preceded by an
                        ending such as 'Appeal dismissed.' or 'I agree.' - and everything after
                        it is cut.
  3. OCR repairs      : words split by OCR are re-joined only when the result is a frequent word in
                        this corpus ('recom m endation' -> 'recommendation', 'C O U R T' -> 'COURT');
                        spaced digits in numbers ('3 7 1/76' -> '371/76'); soft hyphens; '„' -> ','.
  4. Paragraphs       : PDF line breaks are removed inside paragraphs (a line that runs nearly to the
                        right margin continues on the next line); end-of-line hyphenation is undone.
                        Short lines (title block, judge names, headings) stay on their own line.

cases_clean.jsonl fields
  case_id, case_name, court_guess, text,
  pages: [{"page": 1, "printed_page": 285, "start": 0}, ...]  - character offset in `text` where
         each PDF page begins (use it to cite the page of any extracted span)
  boundary: {"start_page", "end_page", "chars_cut_before", "chars_cut_after", "method"}
  stats: counts of header lines removed, words re-joined, etc.
"""
from __future__ import annotations

import argparse
import json
import math
import re
import statistics
import unicodedata
from collections import Counter

import pandas as pd

from common import DATASET_DIR, EXTRACTION_REPORT_CSV, MANIFEST_CSV, PAGES_JSONL

CASES_CLEAN_JSONL = DATASET_DIR / "cases_clean.jsonl"
CLEAN_REPORT_CSV = DATASET_DIR / "clean_report.csv"
CUT_CASES_CSV = DATASET_DIR / "cut_off_cases.csv"
TEXT_CLEAN_DIR = DATASET_DIR / "text_clean"

# ---------------------------------------------------------------------------------------------
# 1. Running headers
# ---------------------------------------------------------------------------------------------
RE_WEB_RETYPED = re.compile(r"\b\d{4}/V\d-SRI-LR-\d+\b", re.I)
RE_WEBSITE_LINE = re.compile(r"^To access the original judge?ment, visit:?\s*LankaLaw\s*$", re.I)
RE_TRAILING_NUMBER = re.compile(r"[)\]\.]\s*(\d{1,4})\s*$")
RE_COURT_ABBR = re.compile(r"^(c\.?\s?a|s\.?\s?c)\.?$", re.I)


def compact(line: str) -> str:
    return re.sub(r"\s+", "", line)


def is_report_title(line: str) -> bool:
    """'Sri Lanka Law Reports' incl. OCR variants ('Sri Lanka Law Repons', 'S ri Lanka', 'Sn Lanka')."""
    letters = re.sub(r"[^a-z]", "", line.lower())
    return len(line) <= 100 and ("lankalaw" in letters or "lawrep" in letters)


def is_volume_line(line: str) -> bool:
    """'(1986) 2 Sri L.R.', '[2013] 1 SRI L.R.', '119821 1 S.L.R', '(1981) 1', '12000} 3 Sri L.R.'."""
    c = compact(line)
    if len(c) > 24 or not re.search(r"\d", c):
        return False
    if re.search(r"(S\.?r\.?[il1]\.?|S\.?n\.?|S\.?|SRI)L\.?R\.?[,.;:j]*$", c, re.I):
        return True
    return bool(re.fullmatch(r"[(\[{1I]?[\dIlO!CD]{4}(-\d{2,4})*[)\]}1!]?\d?", c))


def is_page_number(line: str, expected: int | None) -> bool:
    c = compact(line)
    if not re.fullmatch(r"[\d!Il]{1,4}", c) or not re.search(r"\d", c):
        return False
    if expected is None or not c.isdigit():
        return True
    return int(c) == expected


def strip_page_furniture(lines: list[str], printed: int | None, layout: str) -> tuple[list[str], int]:
    """Remove running header/footer lines from one page. Returns (body lines, n removed)."""
    n0 = len(lines)
    lines = [l for l in lines if not RE_WEBSITE_LINE.match(l)]
    if layout == "court_judgment":
        # Standalone court PDFs have no report title block. Never trim everything
        # before a page number: that can remove the court and the case number.
        body = [line for i, line in enumerate(lines) if not (
            (i < 4 or i >= len(lines) - 4) and (
                re.fullmatch(r"(?:Page\s*)?\d+\s*(?:(?:of|/)\s*\d+)?", line, re.I)
            )
        )]
        return body, n0 - len(body)

    if layout == "web_retyped":
        out, skip = [], set()
        for i, l in enumerate(lines):
            if RE_WEB_RETYPED.search(l) and len(l) < 40:
                skip.add(i)
                if i > 0 and len(lines[i - 1]) < 160 and re.search(r"\bv(s)?\b\.?", lines[i - 1], re.I):
                    skip.add(i - 1)                                 # running title above the marker
                if i + 1 < len(lines) and re.fullmatch(r"\d{1,4}", compact(lines[i + 1])):
                    skip.add(i + 1)                                 # page number below it
        out = [l for i, l in enumerate(lines) if i not in skip]
        return out, n0 - len(out)

    cut = 0
    num_idx = None
    for i in range(min(7, len(lines))):
        if is_page_number(lines[i], printed) and (printed is not None or i <= 2):
            num_idx = i
            break
        if len(lines[i]) > 80:          # reached body text
            break
    if num_idx is not None:
        cut = num_idx + 1
    else:
        for i in range(min(3, len(lines))):
            if len(lines[i]) <= 110 and RE_TRAILING_NUMBER.search(lines[i]) and (
                    i > 0 or re.match(r"^(CA|SC|C\.A\.|S\.C\.)\b", lines[i], re.I)):
                cut = i + 1             # 'sc. Mackinnons v. Grindlays Bank (Sharvananda, C.J.) 285'
                break
    if cut == 0 and lines and RE_COURT_ABBR.match(compact(lines[0])) and len(lines) > 1 \
            and len(lines[1]) <= 90 and re.search(r"\bv(s)?\b\.?", lines[1], re.I):
        cut = 2                         # 'CA / Haripala & Others Vs Mallika ...' with a garbled number
        if len(lines) > 2 and len(compact(lines[2])) <= 5 and re.search(r"\d", lines[2]):
            cut = 3
    # 'Sri Lanka Law Reports' / '(1986) 2 Sri L.R.' lines just after (or instead of) the number
    while cut < min(len(lines), (num_idx or 0) + 4) and (
            is_report_title(lines[cut]) or is_volume_line(lines[cut]) or
            (cut == 0 and RE_COURT_ABBR.match(compact(lines[cut])))):
        cut += 1
    body = lines[cut:]

    # Footer side: header lines that PyMuPDF placed at the bottom, or a bare page number.
    while body and (is_report_title(body[-1]) or is_volume_line(body[-1])
                    or re.fullmatch(r"\d{1,4}", compact(body[-1]))):
        body = body[:-1]
    return body, n0 - len(body)


# ---------------------------------------------------------------------------------------------
# 2. Case boundaries
# ---------------------------------------------------------------------------------------------
RE_COURT_LINE = re.compile(r"(INTHE)?(COURTO?[FPR]APPEAL|SUPREMECOURT|COURTOFCRIMINALAPPEAL|PRIVYCOUNCIL)(OF\w*)?")
RE_V_LINE = re.compile(
    r"^\s*(v|vs|u|r|y)\s*[.,]?[\s\W]*$"            # 'v.' on its own line (OCR: 'u.', 'r.', 'Y.')
    r"|^\s*vs?\s?\.\s"                              # 'vs. Brigadier Wijesekera'
    r"|\s(v|vs)\s?\.?\s"                            # 'Aron Fernando v. Buddhadasa'
    r"|\sv\.?\s*$", re.I)
RE_JUDGE_LINE = re.compile(r"J\s?J?\s*[.,„;:]?\s*$|\bJ\s?[.,„]|C\.\s?J|\bJJ\b|P\.?C\.?,?\s*J|\bJ\s*\(|JUSTICE")
RE_ENDING = re.compile(
    r"\b(dismissed|allowed|granted|refused|affirmed|set aside|quashed|discharged|varied|issued|upheld"
    r"|acquitted|answered|rejected|remitted|struck off|agree[ds]?|ordered)\s*[.,;]?\s*$|\bI\s*agree", re.I)
NAME_STOPWORDS = {"and", "others", "another", "the", "ltd", "limited", "of", "vs", "two", "three", "four",
                  "co", "pvt", "private", "company", "plc", "inc", "re", "in"}


def find_anchors(lines: list[str]) -> list[int]:
    """Indices of court lines that sit inside a title block (party v. party above, judges below)."""
    out = []
    for i, line in enumerate(lines):
        c = re.sub(r"[^A-Z]", "", line.upper())
        if not c or len(c) > 50 or not RE_COURT_LINE.fullmatch(c):
            continue
        if out and i - out[-1] <= 6:                 # 'COURT OF APPEAL' + 'SUPREME COURT' in one block
            continue
        before, after = lines[max(0, i - 8):i], lines[i + 1:i + 6]
        if any(RE_V_LINE.search(b) for b in before) and any(RE_JUDGE_LINE.search(a) for a in after):
            out.append(i)
    return out


def title_start(lines: list[str], anchor: int, floor: int = 0) -> int:
    """First line of the title block that ends at `anchor` (the court line)."""
    v_idx = max((j for j in range(max(floor, anchor - 8), anchor) if RE_V_LINE.search(lines[j])), default=anchor)
    start = v_idx
    for j in range(v_idx - 1, max(floor, v_idx - 5) - 1, -1):
        line = lines[j]
        if (RE_ENDING.search(line) or len(line) > 75 or (line.rstrip().endswith(".") and len(line) > 45)
                or is_report_title(line) or is_volume_line(line)):
            break
        start = j
    return start


def name_tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z]{3,}", text.lower()) if w not in NAME_STOPWORDS}


NEAR_START_LINES = 40   # a title block this close to the top is this case's, even if OCR garbled the names


def find_boundaries(lines: list[str], case_name: str) -> tuple[int, int, str, list[int]]:
    """Return (first line, end line exclusive, method, title-block anchors of other cases cut off at the end).

    This case's title block is the one whose party names match the manifest name, or failing
    that the first one if it is near the top of the file. A title block that matches neither
    can only belong to a *following* case: it may end this case, never start it.
    """
    anchors = find_anchors(lines)
    if not anchors:
        return 0, len(lines), "no_title_block_found", []

    wanted = name_tokens(case_name)
    starts = [title_start(lines, a) for a in anchors]
    scores = [len(wanted & name_tokens(" ".join(lines[s:a]))) / len(wanted) if wanted else 0.0
              for s, a in zip(starts, anchors)]
    best = max(range(len(anchors)), key=lambda k: (scores[k], -k))

    if scores[best] >= 0.5:
        target, method = best, "title_block"
    elif starts[0] <= NEAR_START_LINES:
        target, method = 0, "title_block_near_start"
    else:
        target, method = None, "own_title_not_found"

    start = starts[target] if target is not None else 0
    floor = anchors[target] + 1 if target is not None else 0
    end, cut = len(lines), []
    for k in range(0 if target is None else target + 1, len(anchors)):
        ts = title_start(lines, anchors[k], floor=floor)
        if end == len(lines) and any(RE_ENDING.search(l) for l in lines[max(floor, ts - 4):ts]):
            end = ts
        if ts >= end:
            cut.append(anchors[k])
    return start, end, method, cut


# ---------------------------------------------------------------------------------------------
# 3. OCR repairs
# ---------------------------------------------------------------------------------------------
RE_TOKEN = re.compile(r"^([^A-Za-z]*)([A-Za-z]+(?:['’][A-Za-z]+)*)([^A-Za-z]*)$")
RE_DIGIT_RUN = re.compile(r"\b\d(?: \d)+(?=/\d)|\b\d(?: \d){2,}\b")
MAX_MERGE = 14          # longest run of pieces re-joined into one word ('C O U R T O F ...')
MERGE_MARGIN = 1.5      # a merge must be this much likelier (log10) than leaving the pieces apart
MERGE_MARGIN_NO_SINGLE = 3.0   # ...and more so when no piece is a lone letter: protects names
                               # like 'DE SILVA' / 'DE ALWIS' from becoming 'DESILVA' / 'DEALWIS'
UNKNOWN_SCORE = -12.0   # log10 probability given to a piece that is not a word at all
SAFE_ZIPF = 4.0         # tokens at least this common in English never trigger a repair attempt


class WordJoiner:
    """Re-join words that OCR split apart ('adm inistered', 'S election', 'C O U R T').

    Within a run of tokens (no punctuation inside), choose the grouping with the highest total
    word probability (dynamic programming, like classic word segmentation). Word probabilities
    come from the `wordfreq` English list; legal words it lacks ('functus') fall back to counts
    in this corpus (only words normally written in lower case, so OCR-joined names such as
    'DEALWIS' do not count). Merging costs MERGE_MARGIN, so 'o f the' -> 'of the' (not 'ofthe')
    and 'a part' stays 'a part'. A merge may never create an unknown word.
    """

    def __init__(self, counts: Counter, lower_counts: Counter):
        from wordfreq import zipf_frequency
        self._zipf_en = zipf_frequency
        self.counts = counts
        self.lower_counts = lower_counts
        self.total = sum(counts.values()) or 1
        self.cache: dict[str, float] = {}

    def zipf(self, word: str) -> float:
        w = word.lower()
        z = self.cache.get(w)
        if z is None:
            z = self._zipf_en(w, "en")
            if z == 0 and self.lower_counts.get(w, 0) >= 20:    # domain word missing from wordfreq
                z = min(3.0, math.log10(self.counts[w] / self.total * 1e9) - 1)
            self.cache[w] = z
        return z

    def safe(self, core: str) -> bool:
        return len(core) > 1 and self.zipf(core) >= SAFE_ZIPF

    @staticmethod
    def good_shape(word: str) -> bool:
        return word.islower() or word.isupper() or (word[0].isupper() and word[1:].islower())

    def segment(self, cores: list[str]) -> list[tuple[int, int]]:
        """Best grouping of cores[0:n] as a list of (start, end) spans."""
        n = len(cores)
        best = [0.0] + [-math.inf] * n
        back = [0] * (n + 1)
        for end in range(1, n + 1):
            for start in range(max(0, end - MAX_MERGE), end):
                if best[start] == -math.inf:
                    continue
                if end - start == 1:
                    z = self.zipf(cores[start])
                    score = (z - 9) if z > 0 else UNKNOWN_SCORE
                else:
                    word = "".join(cores[start:end])
                    z = self.zipf(word) if self.good_shape(word) else 0.0
                    if z == 0:
                        continue
                    single = any(len(c) == 1 for c in cores[start:end])
                    score = z - 9 - (MERGE_MARGIN if single else MERGE_MARGIN_NO_SINGLE)
                if best[start] + score > best[end]:
                    best[end], back[end] = best[start] + score, start
        spans, end = [], n
        while end > 0:
            spans.append((back[end], end))
            end = back[end]
        return spans[::-1]

    def fix_line(self, line: str) -> tuple[str, int]:
        toks = line.split()
        parsed = [RE_TOKEN.match(t) for t in toks]
        out, merges, i = [], 0, 0
        while i < len(toks):
            # A run: tokens that are pure words, punctuation only before the first / after the last.
            j = i
            if parsed[i] and not parsed[i].group(3):
                while j + 1 < len(toks) and parsed[j + 1] and not parsed[j + 1].group(1):
                    j += 1
                    if parsed[j].group(3):
                        break
            run = list(range(i, j + 1))
            cores = [parsed[k].group(2) if parsed[k] else None for k in run]
            if len(run) > 1 and None not in cores and not all(self.safe(c) for c in cores):
                for a, b in self.segment(cores):
                    first, last = parsed[run[a]], parsed[run[b - 1]]
                    if b - a == 1:
                        out.append(toks[run[a]])
                    else:
                        out.append(first.group(1) + "".join(cores[a:b]) + last.group(3))
                        merges += b - a - 1
            else:
                out.extend(toks[k] for k in run)
            i = j + 1
        return " ".join(out), merges


def normalise_chars(line: str) -> str:
    line = unicodedata.normalize("NFKC", line)
    line = line.replace("„", ",").replace("■", " ").replace("​", "")
    return re.sub(r"[ \t]+", " ", line).strip()


# ---------------------------------------------------------------------------------------------
# 4. Paragraph reconstruction
# ---------------------------------------------------------------------------------------------
RE_NEW_BLOCK = re.compile(
    r"^(\(?\d{1,3}[).]\s|\([a-z]{1,4}\)\s|\(?[ivx]{1,5}\)\s|Held\b|HELD\b|Per\s|Cases? referred to"
    r"|Cur\.?\s?adv|APPEAL from|APPLICATION for|[A-Z][A-Z .,'-]{2,40},\s*(C\.\s?)?J\.)")


def reflow(lines: list[tuple[int, str]], counts: Counter) -> list[tuple[int, str]]:
    """Merge lines into paragraphs. Input/output: (page, text). Output page = page of first line."""
    if not lines:
        return []
    by_page: dict[int, list[int]] = {}
    for p, l in lines:
        if len(l) > 20:
            by_page.setdefault(p, []).append(len(l))
    width = {p: statistics.median(v) for p, v in by_page.items()}

    paras: list[tuple[int, str]] = [lines[0]]
    stats = Counter()
    for (p_prev, prev), (p, line) in zip(lines, lines[1:]):
        cur_page, cur = paras[-1]
        w = width.get(p_prev, 60)
        if cur.endswith(("­", "-")) and line[:1].islower():
            word_a = re.findall(r"([A-Za-z]+)[­-]$", cur)
            word_b = re.match(r"[A-Za-z]+", line)
            joined = (word_a[0] if word_a else "") + (word_b.group() if word_b else "")
            keep_hyphen = cur.endswith("-") and counts.get(joined.lower(), 0) < 5
            paras[-1] = (cur_page, (cur if keep_hyphen else cur[:-1]) + line)
        elif len(prev) >= 0.8 * w and not RE_NEW_BLOCK.match(line):
            paras[-1] = (cur_page, cur + " " + line)
        else:
            paras.append((p, line))
    return paras


# ---------------------------------------------------------------------------------------------
def clean_case(case_id: str, case_name: str, pages: list[dict], layout: str,
               joiner: WordJoiner, counts: Counter) -> tuple[dict, dict]:
    stats = Counter()
    lines: list[tuple[int, str]] = []           # (page, line)
    printed = {}
    for pg in pages:
        raw = [l.strip() for l in pg["text"].splitlines() if l.strip()]
        body, removed = strip_page_furniture(raw, pg["printed_page_inferred"], layout)
        stats["header_lines_removed"] += removed
        printed[pg["page"]] = pg["printed_page_inferred"]
        lines += [(pg["page"], l) for l in body]

    # Boundaries
    texts = [l for _, l in lines]
    if layout == "court_judgment":
        start, end, method, cut_anchors = 0, len(texts), "standalone_judgment_all_pages", []
    else:
        start, end, method, cut_anchors = find_boundaries(texts, case_name)
    cut_titles = [dict(page=lines[a][0], title=" ".join(texts[title_start(texts, a, floor=end):a]))
                  for a in cut_anchors]
    chars_before = sum(len(t) for t in texts[:start])
    chars_after = sum(len(t) for t in texts[end:])
    kept = lines[start:end]

    # OCR repairs, line by line
    fixed = []
    for p, l in kept:
        if layout == "court_judgment":
            # Observed broken font mappings in modern English court PDFs.
            l = re.sub(r"(?<=[A-Za-z])\u019f(?=[A-Za-z])", "ti", l)
            l = re.sub(r"(?<=[A-Za-z])\u01a9(?=[A-Za-z])", "tt", l)
        l = normalise_chars(l)
        l, n_digit = RE_DIGIT_RUN.subn(lambda m: m.group().replace(" ", ""), l)
        l, n_merge = joiner.fix_line(l)
        stats["digit_runs_joined"] += n_digit
        stats["word_pieces_rejoined"] += n_merge
        if not any(c.isalnum() for c in l):
            stats["junk_lines_removed"] += 1
            continue
        fixed.append((p, l))

    paras = reflow(fixed, counts)
    stats["lines_in"] = len(fixed)
    stats["paragraphs_out"] = len(paras)

    # Assemble text + page offsets
    text_parts, page_map, pos, seen = [], [], 0, set()
    for p, para in paras:
        if p not in seen:
            seen.add(p)
            page_map.append({"page": p, "printed_page": printed.get(p), "start": pos})
        text_parts.append(para)
        pos += len(para) + 1
    text = "\n".join(text_parts)

    boundary = dict(
        start_page=kept[0][0] if kept else None, end_page=kept[-1][0] if kept else None,
        chars_cut_before=chars_before, chars_cut_after=chars_after, method=method,
        cut_off_case_titles=cut_titles)
    record = dict(case_id=case_id, case_name=case_name, text=text, pages=page_map,
                  boundary=boundary, stats=dict(stats))
    if layout == "court_judgment":
        record["layout"] = layout
        record["classification_header"] = "\n".join(pg["text"] for pg in pages[:3])
    return record, stats


def iter_case_pages(path):
    """pages.jsonl is written case by case; yield (case_id, [pages])."""
    current, buf = None, []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            rec = json.loads(line)
            if rec["case_id"] != current and buf:
                yield current, buf
                buf = []
            current = rec["case_id"]
            buf.append(rec)
    if buf:
        yield current, buf


def main() -> None:
    global DATASET_DIR, MANIFEST_CSV, EXTRACTION_REPORT_CSV, PAGES_JSONL
    global TEXT_CLEAN_DIR, CASES_CLEAN_JSONL, CLEAN_REPORT_CSV, CUT_CASES_CSV
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", nargs="*", help="process only these case_ids (for testing)")
    ap.add_argument("--no-txt", action="store_true", help="skip writing dataset/text_clean/*.txt")
    ap.add_argument("--dataset-dir", help="read and write an isolated extraction batch")
    args = ap.parse_args()
    if args.dataset_dir:
        from pathlib import Path
        DATASET_DIR = Path(args.dataset_dir)
        MANIFEST_CSV = DATASET_DIR / "manifest.csv"
        EXTRACTION_REPORT_CSV = DATASET_DIR / "extraction_report.csv"
        PAGES_JSONL = DATASET_DIR / "pages.jsonl"
        TEXT_CLEAN_DIR = DATASET_DIR / "text_clean"
        CASES_CLEAN_JSONL = DATASET_DIR / "cases_clean.jsonl"
        CLEAN_REPORT_CSV = DATASET_DIR / "clean_report.csv"
        CUT_CASES_CSV = DATASET_DIR / "cut_off_cases.csv"

    manifest = pd.read_csv(MANIFEST_CSV)
    manifest = manifest[manifest.include].set_index("case_id")
    layout = pd.read_csv(EXTRACTION_REPORT_CSV).set_index("case_id").layout
    wanted = set(args.only) if args.only else set(manifest.index)

    # Corpus word counts (for deciding whether a re-joined word is real).
    counts, lower_counts = Counter(), Counter()
    for cid, pages in iter_case_pages(PAGES_JSONL):
        if cid in manifest.index:
            for pg in pages:
                words = re.findall(r"[A-Za-z]+(?:['’][A-Za-z]+)*", pg["text"])
                counts.update(w.lower() for w in words)
                lower_counts.update(w for w in words if w.islower())
    joiner = WordJoiner(counts, lower_counts)

    if not args.no_txt:
        TEXT_CLEAN_DIR.mkdir(parents=True, exist_ok=True)
    report, cut_rows = [], []
    out_path = CASES_CLEAN_JSONL if not args.only else DATASET_DIR / "cases_clean.sample.jsonl"
    with open(out_path, "w", encoding="utf-8") as out:
        for cid, pages in iter_case_pages(PAGES_JSONL):
            if cid not in wanted:
                continue
            row = manifest.loc[cid]
            record, stats = clean_case(cid, row.case_name, pages, layout[cid], joiner, counts)
            record["court_guess"] = row.court_guess
            out.write(json.dumps(record, ensure_ascii=False) + "\n")

            if not args.no_txt:
                with open(TEXT_CLEAN_DIR / f"{cid}.txt", "w", encoding="utf-8") as fh:
                    fh.write(f"# {cid} | {row.case_name} | {row.court_guess}\n")
                    starts = {pm["start"]: pm for pm in record["pages"]}
                    pos = 0
                    for para in record["text"].split("\n"):
                        if pos in starts:
                            pm = starts[pos]
                            fh.write(f"\n[page {pm['page']} | printed {pm['printed_page'] or '?'}]\n")
                        fh.write(para + "\n")
                        pos += len(para) + 1

            b = record["boundary"]
            raw_chars = sum(len(re.sub(r"\s+", "", pg["text"])) for pg in pages)
            report.append(dict(case_id=cid, n_pages=len(pages), raw_chars=raw_chars,
                               clean_chars=len(re.sub(r"\s+", "", record["text"])),
                               boundary_method=b["method"], start_page=b["start_page"], end_page=b["end_page"],
                               chars_cut_before=b["chars_cut_before"], chars_cut_after=b["chars_cut_after"],
                               **{k: stats.get(k, 0) for k in ("header_lines_removed", "word_pieces_rejoined",
                                                               "digit_runs_joined", "junk_lines_removed",
                                                               "lines_in", "paragraphs_out")}))

            for t in b["cut_off_case_titles"]:
                cut_rows.append(dict(host_case_id=cid, host_year=row.year, page=t["page"], title=t["title"]))

    rep = pd.DataFrame(report)
    cut = pd.DataFrame(cut_rows, columns=["host_case_id", "host_year", "page", "title"])
    if len(cut):
        # Does the cut-off case also exist as its own file? Match party names within +-1 year.
        names = {cid: name_tokens(n) for cid, n in manifest.case_name.items()}
        def match(r):
            want = name_tokens(r.title)
            best = max(((len(want & toks) / max(1, min(len(want), len(toks))), cid) for cid, toks in names.items()
                        if abs(int(manifest.year[cid]) - int(r.host_year)) <= 1 and cid != r.host_case_id),
                       default=(0, ""))
            return pd.Series({"match_score": round(best[0], 2), "matched_case_id": best[1] if best[0] >= 0.6 else ""})
        cut = pd.concat([cut, cut.apply(match, axis=1)], axis=1)
    if not args.only:
        rep.to_csv(CLEAN_REPORT_CSV, index=False, encoding="utf-8")
        cut.to_csv(CUT_CASES_CSV, index=False, encoding="utf-8")
    else:
        rep.to_csv(DATASET_DIR / "clean_report.sample.csv", index=False, encoding="utf-8")
    print(f"\nWrote {out_path}" + ("" if args.only else f", {CLEAN_REPORT_CSV}")
          + ("" if args.no_txt else f", {TEXT_CLEAN_DIR}/"))
    print(f"  cases: {len(rep)}")
    print("  boundary method:\n" + rep.boundary_method.value_counts().to_string())
    print(f"  cases with text cut before the title: {(rep.chars_cut_before > 300).sum()}"
          f"   cut after (next case): {(rep.chars_cut_after > 0).sum()}")
    print(f"  header lines removed: {rep.header_lines_removed.sum()}   word pieces re-joined: "
          f"{rep.word_pieces_rejoined.sum()}   digit runs joined: {rep.digit_runs_joined.sum()}")
    print(f"  chars kept: {rep.clean_chars.sum() / rep.raw_chars.sum():.1%} of raw (non-space)")
    if len(cut):
        print(f"  following cases cut off the end of a PDF: {len(cut)} "
              f"({(cut.matched_case_id == '').sum()} not found as their own file -> {CUT_CASES_CSV.name})")


if __name__ == "__main__":
    main()
