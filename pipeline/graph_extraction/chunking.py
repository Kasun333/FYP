"""Split the cleaned export into reviewable chunks with exact source offsets."""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from .common import Case, digest, fingerprint, read_json, write_bytes, write_json

CHUNK_FORMAT = 1
PAGE_MARKER = re.compile(r"\[page (\d+)(?:\s*\|\s*printed (?:(\d+)|\?))?\]", re.I)
NUMBERED = re.compile(r"^(?:\((\d+(?:\.\d+)*)\)|(\d+(?:\.\d+)*)(?:[.):]))\s+")
LIST_ITEM = re.compile(r"^(?:\([a-z]+\)|[a-z][.)]|[-•])\s+", re.I)
HEADING = re.compile(r"^(?:held|judg[e]?ment|(?:cases?|authorities) (?:cited|referred to)|order|introduction|background|conclusion)\s*[:.]?$", re.I)
SENTENCE_GAP = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"“‘(])")
TOKENS = re.compile(r"\w+|[^\w\s]", re.UNICODE)


@dataclass(frozen=True)
class Block:
    block_id: str
    kind: str
    source_line: int
    start_char: int
    end_char: int
    page: int | None
    printed_page: int | None
    paragraph_number: str | None
    token_estimate: int


def estimate_tokens(text: str) -> int:
    # Charge separately for punctuation and long words, including non-ASCII text.
    words_and_punctuation = sum(
        math.ceil(len(piece.encode("utf-8")) / 4) for piece in TOKENS.findall(text)
    )
    return max(words_and_punctuation, math.ceil(len(text.encode("utf-8")) / 4))


def logical_blocks(text: str) -> list[Block]:
    blocks = []
    page = None
    printed_page = None
    offset = 0
    for source_line, line in enumerate(text.splitlines(keepends=True), 1):
        stripped = line.strip()
        line_start = offset + len(line) - len(line.lstrip())
        offset += len(line)
        line_end = offset - (len(line) - len(line.rstrip()))
        marker = PAGE_MARKER.fullmatch(stripped)
        if marker:
            page = int(marker[1])
            printed_page = int(marker[2]) if marker[2] else None
            continue
        if not stripped or (offset == len(line) and stripped.startswith("# SLLR-")):
            continue
        numbered = NUMBERED.match(stripped)
        line_kind = "paragraph"
        if HEADING.fullmatch(stripped) or (stripped.isupper() and len(stripped) <= 80):
            line_kind = "heading"
        elif "\t" in line or "|" in stripped:
            line_kind = "table_row"
        elif numbered:
            line_kind = "numbered_paragraph"
        elif LIST_ITEM.match(stripped):
            line_kind = "list_item"
        paragraph_number = (numbered[1] or numbered[2]) if numbered else None
        blocks.append(Block(
            f"b{len(blocks) + 1:05d}", line_kind, source_line, line_start, line_end, page, printed_page,
            paragraph_number, estimate_tokens(stripped),
        ))
    return blocks


def split_long_block(text: str, block: Block, limit: int) -> list[Block]:
    if block.token_estimate <= limit:
        return [block]
    start, end = block.start_char, block.end_char
    sentence_ends = [start + match.start() for match in SENTENCE_GAP.finditer(text[start:end])]
    result = []
    while start < end:
        low, high = start + 1, end
        while low <= high:
            middle = (low + high) // 2
            if estimate_tokens(text[start:middle]) <= limit:
                low = middle + 1
            else:
                high = middle - 1
        stop = high
        if stop < end:
            sentence_end = max((pos for pos in sentence_ends if start < pos <= stop), default=None)
            if sentence_end is not None:
                stop = sentence_end
            else:
                word_end = max((m.start() for m in re.finditer(r"\s+", text[start:stop])), default=0)
                stop = start + word_end if word_end else stop
        stop = start + len(text[start:stop].rstrip())
        result.append(replace(
            block, block_id=f"{block.block_id}.{len(result) + 1}", start_char=start,
            end_char=stop, token_estimate=estimate_tokens(text[start:stop]),
        ))
        start = stop
        while start < end and text[start].isspace():
            start += 1
    return result


def plan_chunks(case: Case, token_limit: int, overlap_limit: int) -> list[tuple[list[Block], int]]:
    if not 0 <= overlap_limit < token_limit or token_limit < 64:
        raise ValueError("Use a chunk limit of at least 64 tokens and a smaller, nonnegative overlap.")
    blocks = [
        piece for block in logical_blocks(case.text)
        for piece in split_long_block(case.text, block, token_limit)
    ]
    if not blocks:
        raise ValueError(f"No judgment content found for {case.case_id}.")
    chunks = []
    start = end = 0
    used = overlap_count = 0
    while end < len(blocks):
        cost = blocks[end].token_estimate + (2 if end > start else 0)
        if used + cost > token_limit:
            chunks.append((blocks[start:end], overlap_count))
            new_start = end
            used = 0
            while new_start > start:
                previous_cost = blocks[new_start - 1].token_estimate + 2
                if used + previous_cost > min(overlap_limit, token_limit - blocks[end].token_estimate):
                    break
                new_start -= 1
                used += previous_cost
            start = new_start
            overlap_count = end - start
            used -= 2 if overlap_count else 0
            continue
        used += cost
        end += 1
    chunks.append((blocks[start:end], overlap_count))
    return chunks


def write_chunks(case: Case, directory: Path, token_limit: int, overlap_limit: int) -> dict:
    settings = {
        "chunk_format": CHUNK_FORMAT,
        "case_id": case.case_id,
        "case_title": case.title,
        "case_metadata": case.metadata,
        "source_sha256": case.source_sha256,
        "token_limit": token_limit,
        "overlap_limit": overlap_limit,
        "token_count_method": "UTF-8 byte and lexical estimate; excludes prompt framing",
    }
    manifest_path = directory / "manifest.json"
    if manifest_path.exists():
        manifest = read_json(manifest_path)
        stored_fingerprint = manifest.get("manifest_sha256")
        if fingerprint({key: value for key, value in manifest.items() if key != "manifest_sha256"}) != stored_fingerprint:
            raise ValueError(f"Generated chunk manifest was modified: {manifest_path}")
        if manifest["settings"] != settings:
            raise ValueError("Chunk inputs changed. Archive the existing case folder or choose a different output root.")
        for entry in manifest["chunks"]:
            for filename, expected_hash in entry["sha256"].items():
                if digest((directory / filename).read_bytes()) != expected_hash:
                    raise ValueError(f"Generated chunk was modified: {directory / filename}")
        return manifest

    entries = []
    for index, (blocks, overlap_count) in enumerate(plan_chunks(case, token_limit, overlap_limit), 1):
        chunk_id = f"chunk_{index:04d}"
        content = "\n\n".join(case.text[b.start_char:b.end_char] for b in blocks).encode("utf-8")
        meta = {
            "case_id": case.case_id,
            "chunk_id": chunk_id,
            "blocks": [asdict(block) for block in blocks],
            "estimated_tokens": sum(b.token_estimate for b in blocks) + 2 * (len(blocks) - 1),
            "overlap_block_ids": [b.block_id for b in blocks[:overlap_count]],
            "overlap_estimated_tokens": sum(b.token_estimate for b in blocks[:overlap_count])
            + 2 * max(overlap_count - 1, 0),
        }
        text_file = directory / f"{chunk_id}.txt"
        meta_file = directory / f"{chunk_id}.meta.json"
        write_bytes(text_file, content)
        write_json(meta_file, meta)
        entries.append({
            "chunk_id": chunk_id,
            "text_file": text_file.name,
            "meta_file": meta_file.name,
            "sha256": {text_file.name: digest(content), meta_file.name: digest(meta_file.read_bytes())},
        })
    manifest = {"settings": settings, "chunks": entries}
    manifest["manifest_sha256"] = fingerprint(manifest)
    write_json(manifest_path, manifest)
    return manifest
