"""Step 1 - Build the case manifest (one row per PDF, one stable case_id per case).

Input : LankaLawCases/cases.csv + the PDFs it points to
Output: dataset/manifest.csv

Columns
  case_id            stable ID used by every later step, e.g. SLLR-1986-V2-024
                     (SLLR-<report year>-V<volume>-<listing no> or -P<start page> for 2012-14)
  year               folder / listing year
  report_years       years printed in the SLLR volume name (e.g. 1978-79)
  volume             SLLR volume number (1-4) when known
  listing_no         number from the file name (order on the lankalaw.net listing)
  start_page         first printed page (only known for 2012-2014 'v1-sri-lr-331.pdf' files)
  case_name          from cases.csv; derived from the file name if missing
  doc_type           single_case | multi_case_part
  include            True if the row should go into the case-level dataset
  court_guess        heuristic from the first 2 pages (Step 4 replaces this)
  n_pages, bytes, sha256
  exact_duplicate_of case_id of an identical file (same bytes or same text)
  same_name_group    group id for rows that share year + case name
  name_group_similarity  text similarity (0-1) with the first member of the group
  exclude_reason     why include=False
  pdf_path, source_url, listing_url
"""
from __future__ import annotations

import argparse
import hashlib
import re
from difflib import SequenceMatcher

import pandas as pd
import pymupdf

from common import DATASET_DIR, MANIFEST_CSV, RAW_DIR, detect_court, normalise_for_compare

# 024-SLLR-SLLR-1986-V-2-ARON-FERNANDO-v.-BUDDHADASA.pdf
# 027-SLLR-SLLR-1978-79-80-V1-RUSTOM-v.-HAPANGAMA-CO.pdf
# 045-SLLR-1984-V1-VISUVALINGAM-....pdf     011-SLLR-SLLR-1982-1-Aloysius-....pdf
RE_SLLR = re.compile(
    r"^(?P<no>\d{3})-SLLR-(?:SLLR-)?(?P<years>\d{4}(?:-\d{2})*)-(?:V-?)?(?P<vol>\d)-(?P<rest>.+)\.pdf$",
    re.IGNORECASE,
)
# v1-sri-lr-331.pdf  (2012-2014: volume + first printed page)
RE_SRILR = re.compile(r"^v(?P<vol>\d)-sri-lr-(?P<page>\d+)\.pdf$", re.IGNORECASE)
# 2012-1-SRI-L.-R.-PARTS-2-adcohc.pdf  (a whole 30-page part with several cases)
# Same-name pairs that are separate judgments score <= 0.21; double reports of one judgment
# with different headnotes score ~0.85 (e.g. Kamalaratne v. Samaratunge, 1998 V2 pp.73 & 288).
NEAR_DUP_THRESHOLD = 0.6

# Files listed as cases on lankalaw.net that are not judgments (checked by hand).
NOT_A_JUDGMENT = {
    "1993/010-SLLR-SLLR-1993-2-DIGEST.pdf": "not a judgment: volume subject index (digest)",
    "1997/025-SLLR-SLLR-1997-V-1-INTERNAL-LETTER-NATIONAL-SAVINGS-BANK.pdf":
        "not a judgment: annex printed after Wijesuriya v. National Savings Bank",
}

RE_PARTS = re.compile(r"^(?P<years>\d{4})-(?P<vol>\d)-SRI-L\.-R\.-PARTS-(?P<part>\d+)-\w+\.pdf$", re.IGNORECASE)


def name_from_filename(rest: str) -> str:
    name = rest.replace("-", " ")
    name = re.sub(r"\bv\.(?=\S)", "v. ", name)          # 'v.Perera' -> 'v. Perera'
    name = re.sub(r"\s+\d$", "", name)                    # trailing '-1' / '-2' download suffix
    return re.sub(r"\s+", " ", name).strip()


def clean_case_name(csv_name, parsed_rest: str | None) -> str:
    if isinstance(csv_name, str) and csv_name.strip():
        name = csv_name.strip()
        if name.lower().endswith(".pdf"):
            name = name[:-4]
        if " " not in name:                                  # 'COEME-v.-KULARATNE-AND-OTHERS'
            return name_from_filename(name)
        return re.sub(r"\s+", " ", name).strip()
    return name_from_filename(parsed_rest) if parsed_rest else ""


def parse_file(year: int, filename: str) -> dict:
    if m := RE_SLLR.match(filename):
        no = int(m["no"])
        return dict(case_id=f"SLLR-{m['years'][:4]}-V{m['vol']}-{no:03d}", report_years=m["years"], volume=int(m["vol"]),
                    listing_no=no, start_page=None, doc_type="single_case", rest=m["rest"])
    if m := RE_SRILR.match(filename):
        page = int(m["page"])
        return dict(case_id=f"SLLR-{year}-V{m['vol']}-P{page:04d}", report_years=str(year), volume=int(m["vol"]),
                    listing_no=None, start_page=page, doc_type="single_case", rest=None)
    if m := RE_PARTS.match(filename):
        part = int(m["part"])
        return dict(case_id=f"SLLR-{year}-V{m['vol']}-PART{part:02d}", report_years=m["years"], volume=int(m["vol"]),
                    listing_no=None, start_page=None, doc_type="multi_case_part", rest=None)
    stem = re.sub(r"\W+", "-", filename.rsplit(".", 1)[0])[:40]
    return dict(case_id=f"SLLR-{year}-X-{stem}", report_years=str(year), volume=None,
                listing_no=None, start_page=None, doc_type="single_case", rest=None)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--raw-dir", default=str(RAW_DIR))
    ap.add_argument("--out", default=str(MANIFEST_CSV))
    args = ap.parse_args()

    raw = pd.read_csv(f"{args.raw_dir}/cases.csv", encoding="utf-8-sig")
    rows, unparsed = [], []
    for i, r in enumerate(raw.itertuples(index=False), 1):
        rel = r.local_file.replace("\\", "/")
        path = f"{args.raw_dir}/{rel}"
        info = parse_file(int(r.year), rel.split("/")[-1])
        if info["case_id"].startswith(f"SLLR-{r.year}-X-"):
            unparsed.append(rel)

        data = open(path, "rb").read()
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            n_pages = doc.page_count
            first_pages = "\n".join(doc[p].get_text() for p in range(min(2, n_pages)))
            full_text = "".join(page.get_text() for page in doc)

        rows.append(dict(
            case_id=info["case_id"], year=int(r.year), report_years=info["report_years"], volume=info["volume"],
            listing_no=info["listing_no"], start_page=info["start_page"],
            case_name=clean_case_name(r.case_name, info["rest"]), doc_type=info["doc_type"],
            court_guess=detect_court(first_pages) if info["doc_type"] == "single_case" else "multiple",
            n_pages=n_pages, bytes=len(data), sha256=hashlib.sha256(data).hexdigest(),
            _text_hash=hashlib.sha1(normalise_for_compare(full_text).encode()).hexdigest(),
            _text=normalise_for_compare(full_text),
            _not_judgment=NOT_A_JUDGMENT.get(rel, ""),
            pdf_path=f"LankaLawCases/{rel}", source_url=r.pdf_url, listing_url=r.listing_url,
        ))
        if i % 250 == 0:
            print(f"  {i}/{len(raw)} files read")

    m = pd.DataFrame(rows)

    # Make sure case_id is unique (append -b, -c ... on collision).
    nth = m.groupby("case_id").cumcount()
    m["case_id"] = m.case_id + nth.map(lambda k: "" if k == 0 else f"-{chr(ord('a') + k)}")
    assert m.case_id.is_unique

    # Exact duplicates: identical bytes or identical normalised text.
    m["exact_duplicate_of"] = ""
    for key in ("sha256", "_text_hash"):
        first = m.groupby(key).case_id.transform("first")
        is_dup = (first != m.case_id) & (m.exact_duplicate_of == "")
        m.loc[is_dup, "exact_duplicate_of"] = first[is_dup]

    # Same year + same case name: could be two judgments in one dispute, or the same report twice.
    m["_name_key"] = m.year.astype(str) + "|" + m.case_name.map(normalise_for_compare)
    m["same_name_group"] = ""
    m["name_group_similarity"] = None
    for g, (key, grp) in enumerate((k, v) for k, v in m.groupby("_name_key") if len(v) > 1):
        first_text = grp.iloc[0]._text
        for idx, row in grp.iterrows():
            m.at[idx, "same_name_group"] = f"G{g + 1:03d}"
            sm = SequenceMatcher(None, first_text[:20000], row._text[:20000], autojunk=False)
            m.at[idx, "name_group_similarity"] = round(sm.ratio(), 3)

    m["exclude_reason"] = ""
    m.loc[m.doc_type == "multi_case_part", "exclude_reason"] = "multi-case part (needs splitting)"
    m.loc[m._not_judgment != "", "exclude_reason"] = m._not_judgment
    m.loc[m.exact_duplicate_of != "", "exclude_reason"] = "exact duplicate of " + m.exact_duplicate_of
    near = (m.same_name_group != "") & (m.name_group_similarity.astype(float) >= NEAR_DUP_THRESHOLD) & (m.exact_duplicate_of == "")
    first_in_group = m.groupby("same_name_group").case_id.transform("first")
    near &= first_in_group != m.case_id
    m.loc[near, "exclude_reason"] = "near duplicate of " + first_in_group[near]
    m["include"] = m.exclude_reason == ""

    cols = ["case_id", "year", "report_years", "volume", "listing_no", "start_page", "case_name", "doc_type",
            "include", "exclude_reason", "court_guess", "n_pages", "bytes", "sha256", "exact_duplicate_of",
            "same_name_group", "name_group_similarity", "pdf_path", "source_url", "listing_url"]
    m = m.sort_values(["year", "volume", "listing_no", "start_page", "case_id"], na_position="last")[cols]
    DATASET_DIR.mkdir(parents=True, exist_ok=True)
    m.to_csv(args.out, index=False, encoding="utf-8")

    inc = m[m.include]
    print(f"\nWrote {args.out}")
    print(f"  rows: {len(m)}   included cases: {len(inc)}   excluded: {(~m.include).sum()}")
    print(f"  pages (included): {inc.n_pages.sum()}")
    print("  excluded by reason:\n" + m[~m.include].exclude_reason.str.replace(r" of .*", "", regex=True)
          .value_counts().to_string())
    print("  court_guess (included):\n" + inc.court_guess.value_counts().to_string())
    print(f"  same-name groups: {m[m.same_name_group != ''].same_name_group.nunique()}")
    if unparsed:
        print(f"  WARNING {len(unparsed)} file names did not match a known pattern, e.g. {unparsed[:3]}")


if __name__ == "__main__":
    main()
