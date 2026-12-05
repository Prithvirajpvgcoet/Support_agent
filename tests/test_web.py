import http.client
import json
import threading
import time
from pathlib import Path

import pytest

from web import AppServer, Session
DATA = json.loads(Path(__file__).with_name('my_conversations.json').read_text(encoding='utf-8'))


def wait_pending(session):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        pending = session.snapshot()['pending']
        if pending:
            return pending
        time.sleep(.01)
    pytest.fail('Approval did not appear')


@pytest.mark.parametrize('answer', [True, False])
@pytest.mark.parametrize('engine', ['native', 'langgraph'])
def test_browser_approval_resumes_exact_request(answer, engine):
    if engine == 'langgraph':
        pytest.importorskip('langgraph.graph')
    session = Session(DATA, engine=engine)
    session.send('Refund BL-10001 Rs 200')
    pending = wait_pending(session)
    assert not any(c['tool'] == 'request_refund' for c in session.tools.calls)
    with pytest.raises(ValueError):
        session.send('Refund BL-10001')
    with pytest.raises(ValueError):
        session.decide('wrong-id', True)
    session.decide(pending['id'], answer)
    assert session.finished.wait(5)
    with pytest.raises(ValueError):
        session.decide(pending['id'], True)
    refunds = [c for c in session.tools.calls if c['tool'] == 'request_refund']
    assert bool(refunds) == answer
    if answer:
        assert refunds[0]['args']['amount'] == 200
        session.reset()
        session.send('Refund BL-10001')
        assert session.finished.wait(5)
        assert sum(c['tool'] == 'request_refund' for c in session.tools.calls) == 1


def test_abandoned_approval_rejects():
    session = Session(DATA, engine='native', approval_timeout=.03)
    session.send('Refund BL-10001')
    assert session.finished.wait(5)
    assert not any(c['tool'] == 'request_refund' for c in session.tools.calls)
    assert session.snapshot()['pending'] is None


def test_sessions_and_snapshot_do_not_leak_data():
    session, other = Session(DATA, engine='native'), Session(DATA, engine='native')
    session.send('Track BL-10003')
    assert session.finished.wait(5)
    snapshot = json.dumps(session.snapshot())
    assert 'Backpack' not in snapshot
    assert 'test.two@example.com' not in snapshot
    assert 'SYSTEM:' not in snapshot
    assert other.snapshot()['messages'] == []
    assert session.csrf != other.csrf


@pytest.fixture
def server():
    app = AppServer(('127.0.0.1', 0), 'native')
    worker = threading.Thread(target=app.serve_forever, daemon=True)
    worker.start()
    yield app
    app.shutdown()
    app.server_close()
    worker.join(timeout=3)


def request(server, method, path, body=None, headers=None):
    connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=5)
    connection.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers or {})
    response = connection.getresponse()
    result = response.status, dict(response.getheaders()), response.read()
    connection.close()
    return result


def test_http_cookie_csrf_and_message(server):
    status, headers, body = request(server, 'GET', '/api/session')
    assert status == 200
    data = json.loads(body)
    assert 'HttpOnly' in headers['Set-Cookie'] and 'SameSite=Strict' in headers['Set-Cookie']
    auth = {'Cookie': headers['Set-Cookie'].split(';')[0], 'X-CSRF-Token': data['csrf']}
    assert request(server, 'POST', '/api/message', {'message': 'Track BL-10002'})[0] == 403
    assert request(server, 'POST', '/api/message', {'message': 'Track BL-10002'}, {**auth, 'Origin': 'https://foreign.example'})[0] == 403
    assert request(server, 'POST', '/api/message', {'message': 'Track BL-10002'}, auth)[0] == 200
    session = next(iter(server.sessions.values()))
    assert session.finished.wait(5)
    status, _, body = request(server, 'GET', '/api/session', headers=auth)
    assert 'shipped' in json.loads(body)['messages'][-1]['content']
    assert request(server, 'POST', '/api/message', {'message': 'Refund BL-10001 Rs 200'}, auth)[0] == 200
    pending = wait_pending(session)
    assert request(server, 'POST', '/api/approval', {'id': pending['id'], 'approved': True}, auth)[0] == 200
    assert session.finished.wait(5)
    assert request(server, 'POST', '/api/approval', {'id': pending['id'], 'approved': True}, auth)[0] == 400
    assert sum(c['tool'] == 'request_refund' for c in session.tools.calls) == 1


@pytest.mark.parametrize('path', ['/.env', '/support/config.py', '/../.env', '/data/orders.json'])
def test_private_files_not_served(server, path):
    assert request(server, 'GET', path)[0] == 404


def test_static_assets_and_host_guard(server):
    for path in ('/', '/app.js', '/style.css'):
        status, headers, body = request(server, 'GET', path)
        assert status == 200 and body
        assert "frame-ancestors 'none'" in headers['Content-Security-Policy']
    assert request(server, 'GET', '/', headers={'Host': 'attacker.example'})[0] == 403
