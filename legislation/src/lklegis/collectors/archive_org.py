"""Collector for Internet Archive items (historical scans of official Ceylon prints)."""
from __future__ import annotations

from urllib.parse import quote

from ..models import SourceRecord
from ..utils.config import load_config
from ..utils.http import PoliteSession
from ..utils.io import utc_now

SOURCE = "archive_org"


def find_item_file(http: PoliteSession, sample: dict) -> list[SourceRecord]:
    cfg = load_config("sources")["sources"][SOURCE]
    ident = sample["identifier"]
    meta = http.get(f"{cfg['base_url']}{cfg['metadata_url']}{ident}").json()
    files = [f for f in meta.get("files", []) if f.get("format") == sample["file_format"]]
    md = meta.get("metadata", {})
    out = []
    for f in files:
        url = f"{cfg['base_url']}{cfg['download_url']}{ident}/{quote(f['name'])}"
        out.append(SourceRecord(
            record_key=f"{SOURCE}:{ident}:{f['name']}", source_name=SOURCE, sample_key=sample["key"],
            discovered_at=utc_now(), source_page_url=f"{cfg['base_url']}/details/{ident}",
            document_url=url, original_filename=f["name"], listing_title=md.get("title"),
            listing_year=sample.get("volume_year"), category_hint="ORDINANCE_VOLUME",
            container_volume=bool(sample.get("container_volume")),
            raw={"item_metadata": {k: md.get(k) for k in ("identifier", "title", "collection", "language",
                                                          "date", "publisher", "rights", "licenseurl")},
                 "file": f},
        ))
    return out
