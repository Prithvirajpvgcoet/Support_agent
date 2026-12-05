"""Local browser demo. Run python web.py, then open http://127.0.0.1:8000.

This is a simulated customer/staff workspace, not a production authentication system.
"""
import argparse
import copy
import json
import secrets
import threading
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from support.classify import enabled
from support.tools import ToolBox
from support.workflow import open_handoff, run_workflow

ROOT = Path(__file__).resolve().parent


class Session:
    def __init__(self, store, engine='auto', approval_timeout=120):
        self.tools = ToolBox(copy.deepcopy(store['orders']), store['policy'], 'test.one@example.com')
        self.orders = [{k: o[k] for k in ('order_id', 'status', 'amount_paid')}
                       for o in store['orders'] if o['customer_email'] == self.tools.customer]
        self.engine = engine
        self.approval_timeout = approval_timeout
        self.csrf = secrets.token_urlsafe(32)
        self.lock = threading.RLock()
        self.decision_event = threading.Event()
        self.finished = threading.Event()
        self.finished.set()
        self.history = []
        self.pending = None
        self.decision = None
        self.busy = False
        self.trace = []
        self.calls = []

    def snapshot(self):
        with self.lock:
            return copy.deepcopy({'csrf': self.csrf, 'messages': self.history, 'busy': self.busy,
                                  'pending': self.pending, 'trace': self.trace, 'calls': self.calls,
                                  'engine': self.engine, 'orders': self.orders})

    def approve(self, payload):
        with self.lock:
            self.decision_event.clear()
            self.decision = None
            self.pending = {**payload, 'id': secrets.token_urlsafe(24)}
        received = self.decision_event.wait(self.approval_timeout)
        with self.lock:
            answer = received and self.decision is True
            self.pending = None
        return self.tools.approver(answer)(payload)

    def decide(self, approval_id, answer):
        with self.lock:
            if not isinstance(answer, bool):
                raise ValueError('Choose approve or reject.')
            if not self.pending or self.pending['id'] != approval_id or self.decision is not None:
                raise ValueError('This approval is no longer pending.')
            self.decision = answer
            self.decision_event.set()

    def send(self, message):
        if not isinstance(message, str) or not message.strip() or len(message) > 12000:
            raise ValueError('Enter a message between 1 and 12,000 characters.')
        with self.lock:
            if self.busy:
                raise ValueError('Finish the current request first.')
            if len(self.history) >= 100:
                raise ValueError('Clear the conversation to continue.')
            self.busy = True
            self.finished.clear()
            self.trace = []
            self.calls = []
            self.history.append({'role': 'user', 'content': message.strip()})
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        start = len(self.tools.calls)
        try:
            state = run_workflow(list(self.history), self.tools, self.approve, self.engine)
            reply, trace, engine = state['reply'], state['trace'], state['engine']
        except Exception:
            reply = open_handoff(self.tools, 'web workflow failed; verify actions before retrying')
            trace, engine = ['handoff'], self.engine
        with self.lock:
            self.history.append({'role': 'assistant', 'content': reply})
            self.trace, self.engine = trace, engine
            # Never expose lookup results, notes, customer records, or model settings.
            self.calls = [{'tool': c['tool'], 'args': dict(c['args'])} for c in self.tools.calls[start:]]
            self.busy = False
            self.finished.set()

    def reset(self):
        with self.lock:
            if self.busy:
                raise ValueError('Finish the current request before clearing the conversation.')
            self.history, self.trace, self.calls = [], [], []
            # Keep ToolBox history to preserve duplicate-refund protection.


class AppServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address, engine='auto'):
        super().__init__(address, Handler)
        self.engine = engine
        self.store = json.loads((ROOT / 'tests/my_conversations.json').read_text(encoding='utf-8'))
        self.sessions = {}
        self.session_lock = threading.Lock()
        self.model_enabled = enabled()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, content, mime='application/json', cookie=None):
        data = json.dumps(content).encode() if mime == 'application/json' else content
        self.send_response(status)
        self.send_header('Content-Type', mime + '; charset=utf-8')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'self'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'")
        if cookie:
            self.send_header('Set-Cookie', cookie)
        self.end_headers()
        self.wfile.write(data)

    def valid_host(self):
        return self.headers.get('Host') in (f'127.0.0.1:{self.server.server_port}', f'localhost:{self.server.server_port}')

    def session(self):
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get('Cookie', ''))
            sid = cookie['basket_session'].value if 'basket_session' in cookie else ''
        except Exception:
            sid = ''
        return self.server.sessions.get(sid)

    def do_GET(self):
        if not self.valid_host():
            return self.reply(403, {'error': 'Local access only.'})
        if self.path == '/api/session':
            session, cookie = self.session(), None
            if session is None:
                with self.server.session_lock:
                    if len(self.server.sessions) >= 32:
                        return self.reply(503, {'error': 'Demo session limit reached. Restart the server.'})
                    sid = secrets.token_urlsafe(32)
                    session = Session(self.server.store, self.server.engine)
                    self.server.sessions[sid] = session
                    cookie = f'basket_session={sid}; HttpOnly; SameSite=Strict; Path=/'
            return self.reply(200, {**session.snapshot(), 'model_enabled': self.server.model_enabled}, cookie=cookie)
        files = {'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'),
                 '/style.css': ('style.css', 'text/css')}
        if self.path not in files:
            return self.reply(404, {'error': 'Not found.'})
        name, mime = files[self.path]
        return self.reply(200, (ROOT / 'frontend' / name).read_bytes(), mime)

    def do_POST(self):
        if not self.valid_host():
            return self.reply(403, {'error': 'Local access only.'})
        session = self.session()
        origin = self.headers.get('Origin')
        if (session is None or self.headers.get('X-CSRF-Token') != session.csrf
                or (origin and origin != 'http://' + self.headers.get('Host', ''))):
            return self.reply(403, {'error': 'Refresh this page before continuing.'})
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 64000:
                raise ValueError('Invalid request size.')
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError('Invalid request.')
            if self.path == '/api/message':
                session.send(body.get('message'))
            elif self.path == '/api/approval':
                session.decide(body.get('id'), body.get('approved'))
            elif self.path == '/api/reset':
                session.reset()
            else:
                return self.reply(404, {'error': 'Not found.'})
        except (ValueError, UnicodeDecodeError):
            return self.reply(400, {'error': 'Request could not be accepted. Check the message or pending approval and refresh.'})
        return self.reply(200, {'ok': True})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', type=int, default=8000)
    parser.add_argument('--engine', choices=['auto', 'native', 'langgraph'], default='auto')
    args = parser.parse_args()
    if args.engine == 'langgraph':
        from langgraph.graph import StateGraph  # Fail early if the requested package is missing.
    server = AppServer(('127.0.0.1', args.port), args.engine)
    print(f'Basket Lane: http://127.0.0.1:{server.server_port}', flush=True)
    print('Local demo only. Customer and staff controls share this workspace. Ctrl+C stops the server.', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
