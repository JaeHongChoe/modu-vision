"""Public team listener, including every v2 method installed in the backend."""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.api.v2 import line_keys
from backend.team_server import make_app


ORIGIN = 'https://team.test'
PASSWORD = 'fixture-password-123'


@pytest.fixture
def team(tmp_path):
    dist = tmp_path / 'dist'
    (dist / 'assets').mkdir(parents=True)
    (dist / 'index.html').write_text('frontend', encoding='utf-8')
    app = make_app(tmp_path, dist, ORIGIN)
    accounts = app.state.accounts
    accounts.bootstrap('admin', PASSWORD)
    accounts.create_user('member', PASSWORD)
    return app, TestClient(app, base_url=ORIGIN)


def login(client, username):
    response = client.post('/api/session/login', headers={'Origin': ORIGIN},
                           json={'username': username, 'password': PASSWORD})
    assert response.status_code == 200, response.text
    assert all(flag in response.headers.get_list('set-cookie')[0].lower()
               for flag in ('httponly', 'secure', 'samesite=strict'))
    return {'Origin': ORIGIN, 'X-CSRF-Token': response.json()['csrf_token']}


STARTED = """
import os, sys
from pathlib import Path
data, dist, origin = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
# As backend.team_server.main names them before it loads the server.
for name, folder in [('VISION_AI_STUDIO_USER_DATA_DIR', 'state'), ('MODU_FLOW_TEMPLATE_DIR', 'flows'),
                     ('MODU_SPLIT_MANIFEST_DIR', 'splits'), ('MODU_THUMBNAIL_CACHE_DIR', 'thumbs')]:
    os.environ[name] = str(data / folder)
from fastapi.testclient import TestClient
from backend.team_server import make_app
with TestClient(make_app(data, dist, origin), base_url=origin) as client:
    assert client.get('/health').status_code == 200
"""


def test_a_start_writes_only_in_the_data_folder(tmp_path):
    """The installed service sees its checkout, which is its working directory, and the home folder read-only: a folder
    made there while the modules load ends the start (deploy/modu-team.service)."""
    data, dist, checkout, home = (tmp_path / name for name in ('data', 'dist', 'checkout', 'home'))
    for folder in (data, dist / 'assets', checkout, home):
        folder.mkdir(parents=True)
    (dist / 'index.html').write_text('frontend', encoding='utf-8')
    env = {name: value for name, value in os.environ.items() if not name.startswith(('MODU_', 'MV_', 'VISION_', 'XDG_'))}
    env.update(HOME=str(home), XDG_CACHE_HOME=str(data / 'cache'), PYTHONPATH=str(Path(__file__).parents[2]))
    reply = subprocess.run([sys.executable, '-c', STARTED, str(data), str(dist), ORIGIN], cwd=checkout, env=env,
                           capture_output=True, text=True, timeout=300)
    assert reply.returncode == 0, reply.stderr[-3000:]
    written = sorted(str(path.relative_to(tmp_path)) for place in (checkout, home) for path in place.rglob('*'))
    assert written == []


def test_display_names_and_account_refusals(team):
    app, client = team
    users = '/api/session/users'
    headers = login(client, 'admin')
    assert client.get('/api/session/me').json()['display_name'] == 'admin'

    credentials = dict(username='inspector-kim', password=PASSWORD, display_name='  김검사  ')
    user = client.post(users, json=credentials, headers=headers).json()
    assert (user['display_name'], user['username']) == ('김검사', 'inspector-kim')
    duplicate = client.post(users, json=credentials, headers=headers)
    assert duplicate.status_code == 422
    assert duplicate.json()['code'] == 'username_taken'
    assert duplicate.json()['details'] == {'field': 'username'}

    url = f"{users}/{user['id']}"
    rejected = client.patch(url, json={'display_name': '김\n검사'}, headers=headers)
    assert rejected.status_code == 422
    assert rejected.json()['code'] == 'invalid_display_name'

    member = TestClient(app, base_url=ORIGIN)
    member_headers = login(member, user['username'])
    # An administrator's password for someone else is temporary until that person replaces it.
    assert member.get('/api/session/people').json()['code'] == 'password_change_required'
    assert member.post('/api/session/password', headers=member_headers,
                       json={'current_password': PASSWORD, 'new_password': 'harbour lamp seven violet'}).is_success
    assert member.patch(url, json={'display_name': '김검수'}, headers=member_headers).json()['code'] == 'forbidden'
    assert client.patch(url, json={'display_name': ' 김검수 '}, headers=headers).json()['display_name'] == '김검수'
    assert member.get('/api/session/me').json()['display_name'] == '김검수'
    assert member.get('/api/session/people').json()['people'][user['username']] == '김검수'


def http_routes(routes):
    """Include mounted FastAPI routers and routes omitted from OpenAPI."""
    for route in routes:
        if hasattr(route, 'effective_candidates'):
            yield from http_routes(route.effective_candidates())
        else:
            original = getattr(route, 'original_route', route)
            for method in getattr(original, 'methods', ()) or ():
                yield method, route.path


def test_anonymous_route_table(team):
    app, client = team
    routes = [(method, path) for method, path in http_routes(app.state.core.routes)
              if path.startswith('/api/v2/')]
    assert any(path.endswith('/thumbnail') for _, path in routes)
    assert any(path.endswith('/original') for _, path in routes)
    for method, template in routes:
        path = re.sub(r'\{[^}]+}', '12345678', template)
        # An address this release does not offer is refused before the sign-in is looked at (line_keys.refused).
        expected = 403 if line_keys.refused(method, path) else 401
        assert client.request(method, path).status_code == expected, (method, path)
    for method, path in [('GET', 'me'), ('POST', 'logout'), ('GET', 'users'),
                         ('POST', 'users'), ('PATCH', 'users/id'), ('PUT', 'users/id/password')]:
        assert client.request(method, '/api/session/' + path).status_code == 401
    assert client.get('/p/12345678/data').text == 'frontend'
    assert client.get('/api/v2/unknown').status_code == 401


def test_session_authority(team):
    app, client = team
    login_path = '/api/session/login'
    credentials = {'username': 'member', 'password': PASSWORD}
    assert client.post(login_path, json=credentials).status_code == 403
    headers = login(client, 'member')
    token = client.cookies.get('__Host-mv-session')
    assert client.get('/api/session/me').json()['username'] == 'member'
    for bad in [{}, {'Origin': ORIGIN}, {**headers, 'Origin': 'https://elsewhere.test'}]:
        assert client.post('/api/v2/projects', headers=bad, json={}).status_code == 403
    project = client.post('/api/v2/projects', headers=headers,
                          json={'name': 'Team', 'task': 'classification'}).json()
    assert project['createdBy'] == 'member'
    path = '/api/v2/projects/' + project['id']
    assert client.get(path + "/access").status_code == 200
    for method, suffix, payload in [('GET', '', None), ('POST', '', credentials),
                                    ('PATCH', '/id', {'disabled': True}), ('PUT', '/id/password', {'password': PASSWORD})]:
        assert client.request(method, '/api/session/users' + suffix, headers=headers, json=payload).status_code == 403
    assert client.post('/api/session/logout', headers=headers).status_code == 200
    with pytest.raises(ValueError):
        app.state.accounts.authenticate(token)
    headers = login(client, 'admin')
    assert client.get(path).json()['id'] == project['id']
    assert client.delete(path, headers=headers).status_code == 200
    assert client.get('/api/accounts/config').status_code == 404


def test_admin_lifecycle(team):
    app, client = team
    headers = login(client, 'admin')
    users = '/api/session/users'
    new = client.post(users, json={'username': 'new', 'password': PASSWORD}, headers=headers).json()
    path = users + '/' + new['id']
    member = TestClient(app, base_url=ORIGIN)
    login(member, 'new')
    assert client.put(path + '/password', json={'password': PASSWORD+'2'}, headers=headers).is_success
    assert member.get('/api/session/me').status_code == 401
    assert client.patch(path, json={'disabled': True}, headers=headers).is_success
    assert member.post('/api/session/login', json={'username':'new','password':PASSWORD+'2'},
                       headers={'Origin':ORIGIN}).status_code == 401
    assert len(client.get(users).json()['users']) == 3


def test_expiry_and_throttle(team):
    app, client = team
    store = app.state.accounts
    expired = store.login('member', PASSWORD, ttl_seconds=-1, transport='cookie')
    client.cookies.set('__Host-mv-session', expired['token'])
    assert client.get('/api/v2/projects').status_code == 401
    for _ in range(10):
        with pytest.raises(ValueError):
            store.login('member', PASSWORD+'x')
    with pytest.raises(ValueError):
        store.login('member', PASSWORD)

def test_script_and_request_limits(team, monkeypatch):
    app, client = team
    token = app.state.core.state.api_token
    assert client.get('/api/v2/projects', headers={'X-Vision-Token':token}).is_success
    headers = login(client, 'admin')
    assert client.post('/api/v2/projects', headers={**headers, 'Content-Length':str(257*1024**2)}).status_code == 413
    assert client.post('/api/session/users', headers={**headers, 'Content-Length':'9000'}).status_code == 413
    assert client.get('/api/v2/projects').headers['cache-control'] == 'no-store'
    assert client.get('/p/abc/train').headers['cache-control'] == 'no-store'


def test_login_rotates_session_and_disable_revokes_access(team):
    app, admin_client = team
    member = TestClient(app, base_url=ORIGIN)
    login(member, 'member')
    original = member.cookies.get('__Host-mv-session')
    login(member, 'member')
    assert member.cookies.get('__Host-mv-session') != original
    admin_headers = login(admin_client, 'admin')
    accounts = admin_client.get('/api/session/users').json()['users']
    identifiers = {user['username']: user['id'] for user in accounts}
    def disable(username):
        return admin_client.patch('/api/session/users/' + identifiers[username],
                                  headers=admin_headers, json={'disabled': True})
    assert disable('admin').status_code == 409
    assert disable('member').is_success
    assert member.get('/api/v2/projects').status_code == 401
    with pytest.raises(ValueError):
        app.state.accounts.authenticate(original)


def test_member_can_edit_another_users_project(team):
    app, client = team
    headers = login(client, 'admin')
    project = client.post('/api/v2/projects', headers=headers,
                          json={'name': 'Shared', 'task': 'classification', 'teamDefaultRole': 'team'}).json()
    path = '/api/v2/projects/' + project['id']
    member = TestClient(app, base_url=ORIGIN)
    authorize = login(member, 'member')
    edited = member.patch(path, headers=authorize, json={'name': 'Renamed'})
    assert edited.is_success, edited.text
    assert edited.json()['createdBy'] == 'admin'
    response = client.get('/api/v2/projects').json()['items']
    assert [(row['name'], row['createdBy']) for row in response] == [('Renamed', 'admin')]


def test_full_account_disk_refuses_login_without_session(team, monkeypatch):
    import sqlite3

    app, api = team

    def full(*args, **kwargs):
        error = sqlite3.OperationalError("database or disk is full")
        error.sqlite_errorcode = sqlite3.SQLITE_FULL
        raise error

    monkeypatch.setattr(app.state.accounts, "login", full)
    response = api.post("/api/session/login", headers={"Origin": ORIGIN},
                        json={"username": "admin", "password": PASSWORD})
    assert response.status_code == 507
    assert response.json()["code"] == "disk_nearly_full"
    assert "set-cookie" not in response.headers
