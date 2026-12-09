"""Read-only, local HTML explorer backed by the existing dataset and history engine.

Run: python -m lklegis serve --port 8765
No additional dependencies, database, data generation, or external requests.
"""
from __future__ import annotations

import argparse
import json
import logging
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .history.engine import load_chain
from .history.query import provision_at
from .parsers.structure import iter_sections, load_structure
from .registry import iter_instruments, load_file
from .utils.config import DATA_DIR, REL_DIR, load_config
from .utils.io import read_json

WEB_DIR = Path(__file__).parent / "web"
FR_ARTICLES = {"10", "11", "12", "13", "14", "14A", "15", "16", "17", "126"}
FR_RELATED = {"3", "4", "35", "80", "118", "120", "121", "122", "123", "124", "125", "140", "155"}


class Explorer:
    """Take a catalog snapshot on launch; restart after rebuilding dataset outputs."""

    def __init__(self):
        self.instruments = {i.legislation_id: i for i in iter_instruments()}
        self.relationships = read_json(REL_DIR / "legislation_relationships.json", {}).get("relationships", [])
        self.configured = {c["principal"] for c in load_config("chains")["chains"]}
        self.summary = read_json(DATA_DIR / "history/history_summary.json", {})
        self.constitution = read_json(DATA_DIR / "constitution/manifest.json", {})
        self.amendment_summaries = {f"LK-CONST-1978-AMD-{r['number']}": r["user_summary"]
                                   for r in self.constitution.get("amendment_catalog", []) if r.get("user_summary")}
        self.summary_entries = {lid + "-SUMMARY": summary for lid, summary in self.amendment_summaries.items()
                                if lid not in self.instruments}
        self.structures = {lid: load_structure(lid) for lid in self.instruments}
        self.histories = {lid: read_json(DATA_DIR / "history" / f"{lid}.versions.json", {})
                          for lid in self.configured if lid in self.instruments}
        load_chain.cache_clear()

    def _instrument(self, lid):
        if lid not in self.instruments:
            raise KeyError("Instrument not found in this dataset")
        return self.instruments[lid]

    def _sections(self, lid):
        doc = self.structures[lid]
        if lid == "LK-CONST-1978" and self.constitution.get("snapshots"):
            latest = max(self.constitution["snapshots"], key=lambda s: s["as_of"])
            doc = self.structures.get(latest["instrument_id"]) or doc
        sections = {}
        if doc:
            for s in iter_sections(doc.body):
                sections.setdefault(f"s{s.label}", {
                    "key": f"s{s.label}", "label": f"{s.unit_name or doc.unit_name or 'Section'} {s.label or '(unnumbered)'}",
                    "heading": s.heading or "", "text": s.text, "page": s.page_start})
            for s in doc.schedules:
                key = f"sch:{s.label.title()} Schedule" if s.label else f"sch:{s.heading}"
                sections.setdefault(key, {"key": key, "label": key[4:], "heading": s.heading or "",
                                          "text": s.text, "page": s.page_start})
        for key, section in self.histories.get(lid, {}).get("sections", {}).items():
            unit = "Article" if lid.startswith("LK-CONST-1978") else "Section"
            sections.setdefault(key, {"key": key, "label": f"{unit} {key[1:]}" if key.startswith("s") and not key.startswith("sch:") else key,
                                      "heading": section.get("heading_original") or "Inserted by amendment",
                                      "text": None, "page": None})
        if lid == "LK-CONST-1978":
            for key, section in sections.items():
                section["focus"] = "fr" if key[1:] in FR_ARTICLES else "related" if key[1:] in FR_RELATED else "other"
        return sections

    def catalog(self):
        return {
            "instruments": [{"id": lid, "title": i.title or lid, "type": i.classification.value,
                             "year": i.year, "history_available": lid in self.configured,
                             "section_count": len(self._sections(lid))} for lid, i in self.instruments.items()],
            "summary_entries": [{"id": lid, "title": f"Constitution Amendment {s['number']} — summary",
                                 "type": "AMENDMENT_SUMMARY", "year": int(s["certified_on_as_supplied"][:4]) if s.get("certified_on_as_supplied") else None,
                                 "history_available": False, "summary_only": True,
                                 "not_enacted": s["enactment_status_as_supplied"] == "NOT_ENACTED"}
                                for lid, s in self.summary_entries.items()],
            "counts": {"instruments": len(self.instruments), "relationships": len(self.relationships),
                       "history_chains": len(self.histories),
                       "review_instructions": sum(s.get("failed_or_unrecognised", 0) for s in self.summary.values())},
        }

    def instrument(self, lid):
        if lid in self.summary_entries:
            s = self.summary_entries[lid]
            return {"id": lid, "title": f"Constitution Amendment {s['number']} — summary", "type": "AMENDMENT_SUMMARY",
                    "year": int(s["certified_on_as_supplied"][:4]) if s.get("certified_on_as_supplied") else None,
                    "summary_only": True, "user_summary": s, "not_enacted": s["enactment_status_as_supplied"] == "NOT_ENACTED",
                    "files": [], "dates": [], "history_available": False, "history_summary": None,
                    "constitution_chain": None, "snapshot": None, "relationships": [],
                    "sections": [{"key": "summary", "label": "Amendment summary", "heading": "User-supplied description", "page": None}]}
        inst = self._instrument(lid)
        files = []
        for lv in inst.language_versions:
            for ref in lv.files:
                source = load_file(ref.file_id)
                files.append({"file_id": ref.file_id, "representation": ref.representation,
                              "url": source.provenance[0].document_url if source and source.provenance else None})
        return {"id": lid, "title": inst.title, "type": inst.classification.value, "year": inst.year,
                "long_title": inst.long_title, "dates": [d.model_dump(mode="json") for d in inst.dates],
                "files": files, "history_available": lid in self.configured,
                "history_summary": self.summary.get(lid),
                "constitution_chain": self.constitution if lid == "LK-CONST-1978" else None,
                "snapshot": inst.metadata_checks.get("constitution_snapshot"),
                "user_summary": self.amendment_summaries.get(lid),
                "sections": [{k: v for k, v in s.items() if k != "text"} for s in self._sections(lid).values()],
                "relationships": [r for r in self.relationships if lid in (r["source_id"], r.get("target_id"))]}

    def section(self, lid, key):
        if lid in self.summary_entries:
            if key != "summary":
                raise KeyError("Summary not found")
            return {"key": key, "label": "Amendment summary", "heading": "User-supplied description", "page": None,
                    "text": self.summary_entries[lid]["summary_text"] or "No description was supplied for this amendment.",
                    "versions": [], "instructions": []}
        self._instrument(lid)
        sections = self._sections(lid)
        if key not in sections:
            raise KeyError("Section not found in this instrument")
        history = self.histories.get(lid, {}).get("sections", {}).get(key, {})
        # The same event selection as the engine, including Act-wide instructions.
        instructions = []
        if lid in self.configured:
            for event in load_chain(lid).events:
                if event.key in (key, "*", "?"):
                    instructions.append({"event_id": event.event_id, "instrument_id": event.instrument_id,
                                         "citation": event.instrument_citation, "enacted_on": event.enacted_on,
                                         "effective_from": event.effective_from, "effective_basis": event.effective_basis,
                                         "target": event.key, **event.ap.model_dump(mode="json")})
        return {**sections[key], "versions": history.get("versions", []), "instructions": instructions}

    def at(self, lid, key, as_of, known_on=None):
        if lid in self.summary_entries:
            raise ValueError("Summary records do not contain legal wording for historical reconstruction.")
        self._instrument(lid)
        if lid not in self.configured:
            raise ValueError("Historical reconstruction is not configured for this instrument. Browse its source text instead.")
        if key not in self._sections(lid):
            raise KeyError("Section not found in this instrument")
        if not as_of:
            raise ValueError("Choose a case date")
        return provision_at(lid, key, date.fromisoformat(as_of), date.fromisoformat(known_on) if known_on else None)


def handler_for(explorer):
    class Handler(BaseHTTPRequestHandler):
        def send_body(self, status, payload, content_type):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; object-src 'none'; frame-ancestors 'none'")
            self.end_headers()
            self.wfile.write(payload)

        def send_json(self, status, value):
            self.send_body(status, json.dumps(value, ensure_ascii=False, default=str).encode("utf-8"), "application/json; charset=utf-8")

        def do_GET(self):
            url = urlsplit(self.path)
            params = parse_qs(url.query)
            get = lambda key: params.get(key, [None])[0]
            assets = {"/": ("index.html", "text/html"), "/index.html": ("index.html", "text/html"),
                      "/app.js": ("app.js", "text/javascript"), "/style.css": ("style.css", "text/css")}
            try:
                if url.path in assets:
                    filename, mime = assets[url.path]
                    self.send_body(200, (WEB_DIR / filename).read_bytes(), f"{mime}; charset=utf-8")
                    return
                if url.path == "/api/catalog":
                    result = explorer.catalog()
                elif url.path == "/api/instrument":
                    result = explorer.instrument(get("id"))
                elif url.path == "/api/section":
                    result = explorer.section(get("id"), get("section"))
                elif url.path == "/api/at":
                    result = explorer.at(get("id"), get("section"), get("date"), get("known_on"))
                else:
                    self.send_json(404, {"error": "Page not found"})
                    return
                self.send_json(200, result)
            except KeyError as exc:
                self.send_json(404, {"error": str(exc.args[0])})
            except ValueError as exc:
                self.send_json(400, {"error": str(exc)})
            except Exception:
                logging.exception("Explorer request failed")
                self.send_json(500, {"error": "Could not read the dataset. Check the terminal for details."})

    return Handler


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("port must be between 1 and 65535")
    with ThreadingHTTPServer(("127.0.0.1", args.port), handler_for(Explorer())) as server:
        print(f"Legislation Explorer: http://127.0.0.1:{args.port}", flush=True)
        print("Read-only local dataset. Press Ctrl+C to stop; restart after rebuilding data.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
