"""Loopback-only HTTP UI/API. Uses the existing embedding environment."""
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from pathlib import Path
import threading
from urllib.parse import unquote, urlsplit

from retrieval.service import SearchEngine, SearchInputError, IndexUnavailable

STATIC = Path(__file__).resolve().parent / 'static'
MAX_REQUEST_BYTES = 65536


class SearchServer(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self, address, engine):
        self.engine = engine
        self.search_slot = threading.BoundedSemaphore(1)
        super().__init__(address, Handler)


class Handler(BaseHTTPRequestHandler):
    server_version = 'LegalLense/1.0'

    def log_message(self, fmt, *args):
        # No query text or credentials in access logs.
        logging.info('%s %s', self.command, urlsplit(self.path).path)

    def respond(self, status, body, content_type='application/json; charset=utf-8'):
        raw = json.dumps(body, ensure_ascii=False).encode('utf-8') if isinstance(body, dict) else body
        self.send_response(status)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(raw)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Referrer-Policy', 'no-referrer')
        self.send_header('Content-Security-Policy', "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def local_request(self):
        port = self.server.server_port
        hosts = {f'127.0.0.1:{port}', f'localhost:{port}'}
        origins = {'http://' + h for h in hosts}
        if (self.headers.get('Host') not in hosts or
            self.headers.get('Origin') not in origins | {None} or
            self.headers.get('Sec-Fetch-Site') == 'cross-site'):
            self.respond(403, {'error': 'This search app accepts local, same-origin requests only.'})
            return False
        return True

    def do_GET(self):
        if not self.local_request():
            return
        path = unquote(urlsplit(self.path).path)
        assets = {'/': ('index.html', 'text/html; charset=utf-8'),
                  '/app.js': ('app.js', 'text/javascript; charset=utf-8'),
                  '/style.css': ('style.css', 'text/css; charset=utf-8')}
        if path in assets:
            filename, mime = assets[path]
            self.respond(200, (STATIC / filename).read_bytes(), mime)
        elif path == '/api/status':
            self.respond(200, self.server.engine.status())
        elif path.startswith('/api/cases/'):
            parts = path[len('/api/cases/'):].split('/')
            if len(parts) not in (1, 2) or (len(parts) == 2 and parts[1] != 'pdf'):
                self.respond(404, {'error': 'Not found.'})
                return
            try:
                if len(parts) == 1:
                    self.respond(200, self.server.engine.case_details(parts[0]))
                else:
                    pdf = self.server.engine.pdf_path(parts[0])
                    if pdf is None:
                        self.respond(404, {'error': 'The local PDF is unavailable.'})
                    else:
                        self.respond(200, pdf.read_bytes(), 'application/pdf')
            except SearchInputError as exc:
                self.respond(404, {'error': str(exc)})
        else:
            self.respond(404, {'error': 'Not found.'})

    def do_POST(self):
        if not self.local_request():
            return
        if urlsplit(self.path).path != '/api/search':
            self.respond(404, {'error': 'Not found.'})
            return
        if self.headers.get_content_type() != 'application/json':
            self.respond(415, {'error': 'Send application/json.'})
            return
        try:
            size = int(self.headers.get('Content-Length', '0'))
            if not 0 < size <= MAX_REQUEST_BYTES:
                self.respond(413, {'error': 'Search request is empty or too large.'})
                return
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError('Expected an object')
        except (ValueError, UnicodeError):
            self.respond(400, {'error': 'Send a valid JSON object.'})
            return
        if not self.server.search_slot.acquire(blocking=False):
            self.respond(429, {'error': 'Another search is running. Please try again shortly.'})
            return
        try:
            result = self.server.engine.search(data.get('query'), data.get('mode', 'hybrid'),
                                               data.get('exclude_case_ids'), through_year=data.get('through_year'))
            self.respond(200, result)
        except SearchInputError as exc:
            self.respond(400, {'error': str(exc)})
        except IndexUnavailable as exc:
            self.respond(503, {'error': str(exc)})
        except Exception:
            logging.exception('Search failed')
            self.respond(503, {'error': 'Search is unavailable. Check the local database, index and model setup; see the server log for details.'})
        finally:
            self.server.search_slot.release()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8765)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')
    engine = SearchEngine()
    with SearchServer(('127.0.0.1', args.port), engine) as server:
        print(f'Legal Lense ready: http://127.0.0.1:{server.server_port} ({len(engine.case_ids)} cases)', flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
