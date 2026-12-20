"""Read pre-move snapshots without changing their stored provenance.

The builders fingerprint their entire Python files, including SQL paths.
Only the exact revisions that moved the SQL files are compatible with these
prior revisions. New builds always record the current files and paths.
"""

# Post-move source SHA-256 -> pre-move source SHA-256.
_PREVIOUS = {
    # build_bm25.py
    "7e7074beb7c03f327599647c804a388b82e6f0f335421cb1f49eb9930e4880cf":
        "3ff54f9cceffdbbe53481ca2a622655af7a8fe942493ab3c1fce518e1d8ab571",
    # embed_bge.py
    "f50997e686a867b855974ba34e2c9d542052265741308a89e9bc38f73770f3ba":
        "6359008c0fb0b054a788c15cf4cda3bffbdff0526e9052ca5e721d319b3453ce",
    # resolve_citations.py
    "ee6d867f49bb56692cb63ef2acbde229315ee968e4d349e11e0532a96f37890a":
        "1381b67d592e93227ca98f7c93a24bdde4a9e3eb8938c98a2ba6b7680d29ca19",
}


def matches(saved, current, field):
    previous = _PREVIOUS.get(current[field])
    return saved == current or (previous is not None and saved == {**current, field: previous})


def previous_citations(payload, digest):
    """Reconstruct the old input names and compare every other byte as usual."""
    inputs = payload['input_sha256'].copy()
    resolver = 'databases/fr_extracted/resolve_citations.py'
    previous = _PREVIOUS.get(inputs[resolver])
    if previous is None:
        return payload
    inputs[resolver] = previous
    inputs['databases/fr_extracted/citation_schema.sql'] = inputs.pop(
        'databases/fr_extracted/schemas/fr/citation_schema.sql')
    return {**payload, 'input_sha256': inputs, 'source_sha256': digest(inputs)}
