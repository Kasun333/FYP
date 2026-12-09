"""Read-only explorer API integration with the collected local sample, when available."""
import json
import threading
from datetime import date
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen

import pytest

from lklegis.explorer import Explorer, handler_for
from lklegis.history.query import provision_at


@pytest.fixture(scope="module")
def explorer():
    value = Explorer()
    if "LK-ACT-2006-10" not in value.instruments:
        pytest.skip("Collected legislation sample is not installed")
    return value


@pytest.fixture(scope="module")
def server(explorer):
    with ThreadingHTTPServer(("127.0.0.1", 0), handler_for(explorer)) as httpd:
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{httpd.server_port}"
        finally:
            httpd.shutdown()
            thread.join(timeout=5)


def get_json(server, path, **params):
    with urlopen(server + path + "?" + urlencode(params), timeout=15) as response:
        return json.load(response)


def test_catalog_uses_actual_instruments_and_relationships(server, explorer):
    data = get_json(server, "/api/catalog")
    assert data["counts"]["instruments"] == len(explorer.instruments)
    assert data["counts"]["relationships"] == len(explorer.relationships)
    assert {i["id"] for i in data["instruments"]} == set(explorer.instruments)


def test_all_collected_instruments_have_browsable_provisions(server, explorer):
    for lid in explorer.instruments:
        data = get_json(server, "/api/instrument", id=lid)
        assert data["title"] == explorer.instruments[lid].title
        assert data["sections"]
        section = get_json(server, "/api/section", id=lid, section=data["sections"][0]["key"])
        assert section["text"] is not None
        assert all(lid in (r["source_id"], r.get("target_id")) for r in data["relationships"])


@pytest.mark.parametrize("when,known_on", [("2015-06-15", None), ("2015-06-15", "2015-06-15"),
                                         ("2018-06-01", None), ("2005-01-01", None)])
def test_lookup_returns_existing_engine_result(server, when, known_on):
    params = {"id": "LK-ACT-2006-10", "section": "s7", "date": when}
    if known_on:
        params["known_on"] = known_on
    actual = get_json(server, "/api/at", **params)
    expected = provision_at(params["id"], "s7", date.fromisoformat(when), date.fromisoformat(known_on) if known_on else None)
    assert actual == expected


def test_timeline_and_source_instructions_are_from_existing_data(server, explorer):
    data = get_json(server, "/api/section", id="LK-ACT-2006-10", section="s7")
    assert data["versions"] == explorer.histories["LK-ACT-2006-10"]["sections"]["s7"]["versions"]
    assert data["instructions"] and all(row["instruction_text"] for row in data["instructions"])


@pytest.mark.parametrize("path,params,status", [
    ("/api/at", {"id": "LK-ACT-2006-10", "section": "s7", "date": "bad"}, 400),
    ("/api/at", {"id": "LK-ACT-2006-10", "section": "s7"}, 400),
    ("/api/at", {"id": "LK-ACT-2017-24", "section": "s1", "date": "2015-01-01"}, 400),
    ("/api/section", {"id": "LK-ACT-2006-10", "section": "s999999"}, 404),
    ("/api/instrument", {"id": "../../config/history"}, 404),
    ("/../config/history.yaml", {}, 404),
])
def test_invalid_inputs_and_unconfigured_history_are_explicit(server, path, params, status):
    with pytest.raises(HTTPError) as exc:
        get_json(server, path, **params)
    assert exc.value.code == status
    assert json.load(exc.value)["error"]


@pytest.mark.parametrize("path,mime", [("/", "text/html"), ("/app.js", "text/javascript"), ("/style.css", "text/css")])
def test_local_assets_serve_without_external_dependencies(server, path, mime):
    with urlopen(server + path, timeout=5) as response:
        assert response.status == 200
        assert response.headers["Content-Type"].startswith(mime)
        assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]
        assert response.read()
