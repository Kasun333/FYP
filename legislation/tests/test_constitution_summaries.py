from lklegis.constitution_summaries import parse_summaries, import_summaries
from lklegis.utils.io import write_json, read_json

PASTE = """1st Amendment – Certified – 20/11/1978
Amendment of Article 140 to change jurisdiction.
2nd Amendment – Certified – 26/02/1979
3rd Amendment – Certified – 27/08/1982
Insertion of paragraph (3 A) of Article 31.
Amendment of Article 38 regarding office.
12th Amendment (Not enacted.)
Presented but not proceeded with.
"""


def test_empty_description_is_not_borrowed_from_next_amendment():
    rows = parse_summaries(PASTE)
    assert rows[1]["description_missing"] and rows[1]["summary_text"] == ""
    assert len(rows[2]["changes"]) == 2
    assert rows[2]["changes"][0]["article_references_as_written"] == ["31"]
    assert rows[-1]["certified_on_as_supplied"] is None
    assert rows[-1]["enactment_status_as_supplied"] == "NOT_ENACTED"
    assert all(not r["replay_eligible"] for r in rows)


def test_import_preserves_existing_evidence_and_is_idempotent(tmp_path):
    path = tmp_path / "paste.txt"
    path.write_text(PASTE, encoding="utf-8")
    original = {"number": 1, "status": "ENACTED", "certified_on": "1978-11-21",
                "original_collected": True, "evidence": "Existing original evidence"}
    write_json(tmp_path / "manifest.json", {"amendment_catalog": [original], "snapshots": [{"as_of": "2001-10-03"}]})
    result = import_summaries(path, tmp_path)
    assert result["conflicts"] == [1]
    import_summaries(path, tmp_path)
    manifest = read_json(tmp_path / "manifest.json")
    row = manifest["amendment_catalog"][0]
    assert all(row[k] == v for k,v in original.items())
    assert len(row["summary_sources"]) == 1
    assert len(manifest["user_supplied_summary_sources"]) == 1
    assert manifest["snapshots"] == [{"as_of": "2001-10-03"}]
    report = read_json(tmp_path / "user_supplied_amendment_summaries.json")
    assert (tmp_path / report["stored_source"]).read_bytes() == path.read_bytes()
