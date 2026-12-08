"""HTTP transport compatibility module.

Socket handling lives here; route dispatch lives in ``backend.api.router``.
The public imports are retained because the demo server and existing tests use
``backend.http.PlatformHandler`` and ``ThreadingHTTPServer``.
"""

import json
import logging
import os
import re
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from backend.api.errors import Problem
from backend.api.router import api, docs
from backend.database import ROOT, uid


class PlatformHandler(BaseHTTPRequestHandler):
    """Translate HTTP requests into application-router calls."""

    def handle_api(self):
        request_id = uid()
        path = urlsplit(self.path).path
        status, mime = 200, 'application/json'
        try:
            configured_hosts = os.environ.get('BASKET_ALLOWED_HOSTS')
            allowed_hosts = {value.strip() for value in configured_hosts.split(',') if value.strip()} if configured_hosts else {
                f'{host}:{self.server.server_port}' for host in ('localhost', '127.0.0.1')
            }
            if self.headers.get('Host') not in allowed_hosts:
                raise Problem(403, 'Host not allowed')
            configured_origins = os.environ.get('BASKET_ALLOWED_ORIGINS')
            allowed_origins = {value.strip() for value in configured_origins.split(',') if value.strip()} if configured_origins else {None, 'http://' + self.headers['Host']}
            if self.headers.get('Origin') not in allowed_origins:
                raise Problem(403, 'Origin denied')
            assets = {
                '/': ('index.html', 'text/html'),
                '/app.js': ('app.js', 'text/javascript'),
                '/style.css': ('style.css', 'text/css'),
            }
            if self.command == 'GET' and path in ('/healthz', '/readyz'):
                if path == '/readyz':
                    with self.server.database.connect() as db:
                        db.execute('SELECT 1').fetchone()
                result = {'status': 'ok', 'service': 'basket-lane',
                          'database': 'ready' if path == '/readyz' else 'not-checked'}
            elif self.command == 'GET' and path in assets:
                name, mime = assets[path]
                result = (ROOT / 'frontend' / name).read_bytes()
            elif self.command == 'GET' and re.fullmatch(r'/js/[a-z0-9_-]+\.js', path):
                module_path = (ROOT / 'frontend' / path.lstrip('/')).resolve()
                js_root = (ROOT / 'frontend' / 'js').resolve()
                if js_root not in module_path.parents or not module_path.is_file():
                    raise Problem(404, 'Unknown route')
                mime = 'text/javascript'
                result = module_path.read_bytes()
            elif self.command == 'GET' and path == '/openapi.json':
                result = docs()
            elif path.startswith('/api/'):
                body = {}
                if self.command == 'POST':
                    if self.headers.get_content_type() != 'application/json':
                        raise Problem(415, 'Expected JSON')
                    size = int(self.headers.get('Content-Length', 0))
                    if not 0 < size <= 65536:
                        raise Problem(400, 'Invalid request size')
                    body = json.loads(self.rfile.read(size))
                    if not isinstance(body, dict):
                        raise Problem(400, 'Expected object')
                token = self.headers.get('Authorization', '').removeprefix('Bearer ')
                with self.server.database.connect(self.command == 'POST') as db:
                    query = {key: values[-1] for key, values in parse_qs(urlsplit(self.path).query).items()}
                    result = api(db, self.command, path[5:], body, token, self.server.engine, query)
            else:
                raise Problem(404, 'Unknown route')
        except Problem as error:
            status, result = error.status, {'error': str(error), 'code': error.code,
                                            'request_id': request_id}
        except (ValueError, UnicodeError):
            status, result = 400, {'error': 'Invalid input', 'request_id': request_id}
        except sqlite3.IntegrityError:
            logging.exception('record conflict %s', request_id)
            status, result = 409, {'error': 'Record conflict', 'request_id': request_id}
        except Exception:
            logging.exception('request failed %s', request_id)
            status, result = 500, {'error': 'Unable to complete request', 'request_id': request_id}

        payload = result if isinstance(result, bytes) else json.dumps(result).encode()
        self.send_response(status)
        for key, value in {
            'Content-Type': mime + '; charset=utf-8',
            'Content-Length': str(len(payload)),
            'Cache-Control': 'no-store',
            'X-Request-ID': request_id,
            'Content-Security-Policy': "default-src 'self'; frame-ancestors 'none'; base-uri 'none'",
            'X-Content-Type-Options': 'nosniff',
        }.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(payload)
        logging.info(json.dumps(dict(request_id=request_id, method=self.command, status=status)))

    do_GET = do_POST = handle_api

    def log_message(self, *args):
        pass
