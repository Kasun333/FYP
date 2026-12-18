"""Add offline citation IDs while preserving every byte of the extraction payload.

The extraction fingerprint excludes these derived IDs; a separate file fingerprint
in the citation registry audits the complete annotated JSON.
"""
import json

DECODER = json.JSONDecoder()


def skip_space(text, pos):
    while pos < len(text) and text[pos].isspace():
        pos += 1
    return pos


def members(text, start):
    assert text[start] == '{'
    pos = skip_space(text, start + 1)
    result = []
    while text[pos] != '}':
        key_start = pos
        key, pos = DECODER.raw_decode(text, pos)
        pos = skip_space(text, pos)
        assert text[pos] == ':'
        value_start = skip_space(text, pos + 1)
        _, value_end = DECODER.raw_decode(text, value_start)
        result.append((key, key_start, value_start, value_end))
        pos = skip_space(text, value_end)
        if text[pos] == ',':
            pos = skip_space(text, pos + 1)
        else:
            assert text[pos] == '}'
    return result


def citation_objects(text):
    top = {r[0]: r for r in members(text, skip_space(text, 0))}
    authority = {r[0]: r for r in members(text, top['authority'][2])}
    pos = skip_space(text, authority['cases_cited'][2] + 1)
    result = []
    while text[pos] != ']':
        result.append(pos)
        _, pos = DECODER.raw_decode(text, pos)
        pos = skip_space(text, pos)
        if text[pos] == ',':
            pos = skip_space(text, pos + 1)
        else:
            assert text[pos] == ']'
    return result


def strip_citation_ids(raw):
    text = raw.decode('utf-8')
    edits = []
    for start in citation_objects(text):
        fields = members(text, start)
        for n, (key, key_start, _, end) in enumerate(fields):
            if key != 'cited_case_id':
                continue
            if n + 1 < len(fields):
                edits.append((key_start, fields[n + 1][1]))
            elif n:
                edits.append((fields[n - 1][3], end))
            else:
                edits.append((key_start, end))
    for start, end in sorted(edits, reverse=True):
        text = text[:start] + text[end:]
    return text.encode('utf-8')


def annotate(raw, targets):
    """targets maps 1-based local-report citation ordinals to IDs or None."""
    base = strip_citation_ids(raw)
    text = base.decode('utf-8')
    edits = []
    for ordinal, start in enumerate(citation_objects(text), 1):
        if ordinal not in targets:
            continue
        fields = members(text, start)
        if not fields:
            raise ValueError('Cannot annotate an empty citation')
        pos = fields[0][1]
        whitespace = text[start + 1:pos]
        insertion = '"cited_case_id": ' + json.dumps(targets[ordinal]) + ',' + whitespace
        edits.append((pos, insertion))
    for pos, insertion in reversed(edits):
        text = text[:pos] + insertion + text[pos:]
    result = text.encode('utf-8')
    if strip_citation_ids(result) != base:
        raise ValueError('Citation annotation changed the extraction payload')
    return result
