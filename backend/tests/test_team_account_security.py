"""Self-service passwords, temporary passwords, password quality and session expiry on the team listener.

Time is a fake clock on the account store; nothing sleeps.
"""
import json
import sqlite3
import time

import pytest
from fastapi.testclient import TestClient

from backend.password_policy import problem
from backend.team_server import SessionPolicy, make_app

ORIGIN = 'https://team.test'
PASSWORD = 'fixture-password-123'
STRONG = 'harbour lamp seven violet'
HOUR = 3600


class Clock:
    def __init__(self):
        self.value = time.time()

    def __call__(self):
        return self.value

    def advance(self, seconds):
        self.value += seconds


@pytest.fixture
def team(tmp_path):
    dist = tmp_path / 'dist'
    (dist / 'assets').mkdir(parents=True)
    (dist / 'index.html').write_text('frontend', encoding='utf-8')
    app = make_app(tmp_path, dist, ORIGIN, policy=SessionPolicy(8, 12))
    clock = Clock()
    app.state.accounts.now = clock
    app.state.accounts.bootstrap('admin', PASSWORD)
    app.state.accounts.create_user('member', PASSWORD)
    return app, clock


def client(app):
    return TestClient(app, base_url=ORIGIN)


def login(browser, username, password=PASSWORD):
    response = browser.post('/api/session/login', headers={'Origin': ORIGIN},
                            json={'username': username, 'password': password})
    assert response.status_code == 200, response.text
    return {'Origin': ORIGIN, 'X-CSRF-Token': response.json()['csrf_token']}


def audit(app, action):
    with sqlite3.connect(app.state.accounts.path) as db:
        return [json.loads(row[0]) for row in
                db.execute('SELECT details FROM permission_audit WHERE action=?', (action,))]


@pytest.mark.parametrize('password, reason', [
    ('short-pass', 'too_short'),
    ('aaaaaaaaaaaa', 'repeated'),
    ('abcabcabcabc', 'repeated'),
    ('aabbaabbaabb', 'repeated'),
    ('1234567890123', 'sequential'),
    ('abcdefghijklm', 'sequential'),
    ('poiuytrewqpoiu', 'sequential'),
    ('1q2w3e4r5t6y', 'sequential'),
    ('my-member-secret-word', 'contains_username'),
    ('Password1234!', 'common'),
    ('qwerty123456!', 'common'),
    ('!!saranghae2026', 'common'),
    ('2026-qwerty-!!', 'common'),
])
def test_password_rules(password, reason):
    assert problem(password, 'member') == reason


@pytest.mark.parametrize('password', [STRONG, 'Q7#mv-pallet-ridge', '검사라인 셋째 줄 창가', PASSWORD])
def test_reasonable_passwords_pass(password):
    assert problem(password, 'member') is None


def test_legacy_weak_password_requires_change_after_sign_in(team):
    app, _ = team
    weak = "aaaaaaaaaaaa"
    user = app.state.accounts.create_user("legacy", weak)
    # A pre-upgrade account has no pending change flag.
    with sqlite3.connect(app.state.accounts.path) as db:
        db.execute("update users set must_change_password=0 where id=?", (user["id"],))
    browser = client(app)
    headers = login(browser, "legacy", weak)
    assert browser.get("/api/session/me").json()["password_change_required"]
    assert browser.get("/api/v2/projects").json()["code"] == "password_change_required"
    changed = browser.post("/api/session/password", headers=headers,
                           json={"current_password": weak, "new_password": STRONG})
    assert changed.status_code == 200, changed.text
    login(browser, "legacy", STRONG)
    assert browser.get("/api/v2/projects").status_code == 200


def test_admin_refusals_name_the_rule(team):
    app, _ = team
    admin = client(app)
    headers = login(admin, 'admin')
    for password, reason in [('aaaaaaaaaaaa', 'repeated'), ('newcomer-2026-x', 'contains_username'),
                             ('Password1234!', 'common'), ('short', 'too_short')]:
        refused = admin.post('/api/session/users', headers=headers,
                             json={'username': 'newcomer', 'password': password})
        assert refused.status_code == 422, refused.text
        body = refused.json()
        assert (body['code'], body['details']['reason']) == ('weak_password', reason)
        assert body['message']  # Korean sentence telling what to change
    member_id = next(u['id'] for u in admin.get('/api/session/users').json()['users'] if u['username'] == 'member')
    reset = admin.put(f'/api/session/users/{member_id}/password', headers=headers, json={'password': 'member-member-1'})
    assert reset.json()['details']['reason'] == 'contains_username'


def test_temporary_password_blocks_everything_until_changed(team):
    app, _ = team
    admin = client(app)
    headers = login(admin, 'admin')
    created = admin.post('/api/session/users', headers=headers,
                         json={'username': 'inspector', 'password': PASSWORD}).json()
    assert created['password_change_required'] is True

    person = client(app)
    own = login(person, 'inspector')
    me = person.get('/api/session/me').json()
    assert me['password_change_required'] is True
    for method, path in [('GET', '/api/v2/projects'), ('POST', '/api/v2/projects'), ('GET', '/api/session/people'),
                         ('GET', '/api/v2/assistant/status'), ('POST', '/api/session/activity')]:
        refused = person.request(method, path, headers=own, json={'name': 'x', 'task': 'classification'})
        assert refused.status_code == 403, (method, path)
        assert refused.json()['code'] == 'password_change_required'

    change = '/api/session/password'
    wrong = person.post(change, headers=own, json={'current_password': 'not-the-password', 'new_password': STRONG})
    assert wrong.json()['code'] == 'invalid_current_password'
    same = person.post(change, headers=own, json={'current_password': PASSWORD, 'new_password': PASSWORD})
    assert same.json()['code'] == 'same_password'
    weak = person.post(change, headers=own, json={'current_password': PASSWORD, 'new_password': 'inspector-2026'})
    assert weak.json()['details'] == {'field': 'new_password', 'reason': 'contains_username', 'minLength': 12}
    done = person.post(change, headers=own, json={'current_password': PASSWORD, 'new_password': STRONG})
    assert done.status_code == 200, done.text
    assert person.get('/api/v2/projects').status_code == 200
    assert person.get('/api/session/me').json()['password_change_required'] is False
    assert audit(app, 'account.password.self') == [{'user_id': created['id'], 'was_temporary': True}]
    login(client(app), 'inspector', STRONG)


def test_admin_reset_is_temporary_but_own_reset_and_install_admin_are_not(team):
    app, _ = team
    admin = client(app)
    headers = login(admin, 'admin')
    assert admin.get('/api/session/me').json()['password_change_required'] is False
    users = {u['username']: u['id'] for u in admin.get('/api/session/users').json()['users']}
    assert admin.put(f"/api/session/users/{users['member']}/password", headers=headers,
                     json={'password': STRONG}).is_success
    person = client(app)
    login(person, 'member', STRONG)
    assert person.get('/api/v2/projects').json()['code'] == 'password_change_required'
    assert audit(app, 'account.password')[-1]['temporary'] is True
    assert admin.put(f"/api/session/users/{users['admin']}/password", headers=headers,
                     json={'password': STRONG}).is_success
    again = client(app)
    login(again, 'admin', STRONG)
    assert again.get('/api/v2/projects').status_code == 200


def test_self_change_keeps_this_session_and_ends_the_others(team):
    app, _ = team
    here, elsewhere = client(app), client(app)
    headers = login(here, 'member')
    login(elsewhere, 'member')
    changed = here.post('/api/session/password', headers=headers,
                        json={'current_password': PASSWORD, 'new_password': STRONG})
    assert changed.status_code == 200, changed.text
    assert here.get('/api/v2/projects').status_code == 200
    ended = elsewhere.get('/api/v2/projects')
    assert ended.status_code == 401 and ended.headers['x-session-end'] == 'ended'
    assert ended.json()['details'] == {'reason': 'ended'}


def test_wrong_current_password_counts_towards_lockout(team):
    from backend.engine.shared_accounts import DEVICE_LOCK_AFTER

    app, _ = team
    person = client(app)
    headers = login(person, 'member')
    body = {'current_password': 'wrong-password-x', 'new_password': STRONG}
    # The browser signed in, so it holds a device marker and draws on its own small budget (security review RV-1).
    codes = [person.post('/api/session/password', headers=headers, json=body).json()['code']
             for _ in range(DEVICE_LOCK_AFTER + 1)]
    assert codes[:DEVICE_LOCK_AFTER] == ['invalid_current_password'] * DEVICE_LOCK_AFTER
    assert codes[DEVICE_LOCK_AFTER] == 'rate_limited'


def test_idle_limit_with_reads_only(team):
    app, clock = team
    person = client(app)
    login(person, 'member')
    clock.advance(8 * HOUR - 60)
    assert person.get('/api/v2/projects').status_code == 200  # reads do not extend the session
    clock.advance(61)
    expired = person.get('/api/v2/projects')
    assert expired.status_code == 401
    assert expired.headers['x-session-end'] == 'idle'
    me = person.get('/api/session/me')
    assert (me.status_code, me.json()['code'], me.json()['details']['reason']) == (401, 'session_expired', 'idle')


def test_activity_extends_up_to_the_absolute_limit(team):
    app, clock = team
    person = client(app)
    headers = login(person, 'member')
    started = clock()
    for _ in range(5):
        clock.advance(2 * HOUR)
        state = person.post('/api/session/activity', headers=headers).json()['session']
    # 10 h after login: idle would allow 18 h, the absolute limit caps it at 12 h.
    assert state['expires_at'] == pytest.approx(started + 12 * HOUR)
    assert state['absolute_expires_at'] == pytest.approx(started + 12 * HOUR)
    clock.advance(2 * HOUR - 1)
    assert person.get('/api/v2/projects').status_code == 200
    clock.advance(2)
    expired = person.get('/api/v2/projects')
    assert expired.headers['x-session-end'] == 'absolute'


def test_changes_count_as_activity(team):
    app, clock = team
    person = client(app)
    headers = login(person, 'member')
    clock.advance(7 * HOUR)
    assert person.post('/api/v2/projects', headers=headers, json={'name': 'Line', 'task': 'classification'}).is_success
    clock.advance(7 * HOUR - 3600)  # 13 h after login would be past the absolute limit; 6 h idle is not
    assert person.get('/api/v2/projects').headers['x-session-end'] == 'absolute'


def test_write_at_expiry_is_refused_not_applied(team):
    app, clock = team
    person = client(app)
    headers = login(person, 'member')
    clock.advance(8 * HOUR + 1)
    refused = person.post('/api/v2/projects', headers=headers, json={'name': 'Lost', 'task': 'classification'})
    assert refused.status_code == 401 and refused.headers['x-session-end'] == 'idle'
    admin = client(app)
    login(admin, 'admin')
    assert all(row['name'] != 'Lost' for row in admin.get('/api/v2/projects').json()['items'])


def test_reasons_for_missing_and_logged_out_sessions(team):
    app, _ = team
    person = client(app)
    assert person.get('/api/v2/projects').headers['x-session-end'] == 'missing'
    headers = login(person, 'member')
    token = person.cookies.get('__Host-mv-session')
    person.post('/api/session/logout', headers=headers)
    person.cookies.set('__Host-mv-session', token)
    assert person.get('/api/v2/projects').headers['x-session-end'] == 'ended'


def test_me_reports_expiry_and_renew_replaces_the_session(team):
    app, clock = team
    person = client(app)
    headers = login(person, 'member')
    started = clock()
    me = person.get('/api/session/me').json()['session']
    assert me['expires_at'] == pytest.approx(started + 8 * HOUR)
    assert me['absolute_expires_at'] == pytest.approx(started + 12 * HOUR)
    assert (me['idle_seconds'], me['absolute_seconds']) == (8 * HOUR, 12 * HOUR)
    old = person.cookies.get('__Host-mv-session')
    for step in (6 * HOUR, 5 * HOUR + 55 * 60):
        clock.advance(step)
        assert person.post('/api/session/activity', headers=headers).is_success
    wrong = person.post('/api/session/renew', headers=headers, json={'password': 'not-my-password'})
    assert wrong.json()['code'] == 'invalid_current_password'
    renewed = person.post('/api/session/renew', headers=headers, json={'password': PASSWORD})
    assert renewed.status_code == 200, renewed.text
    assert renewed.json()['session']['absolute_expires_at'] == pytest.approx(clock() + 12 * HOUR)
    assert person.cookies.get('__Host-mv-session') != old
    clock.advance(10 * 60)
    assert person.get('/api/v2/projects').status_code == 200
    with pytest.raises(ValueError):
        app.state.accounts.authenticate(old)


def test_session_policy_limits(monkeypatch):
    policy = SessionPolicy.from_environment({'MODU_SESSION_IDLE_HOURS': '1', 'MODU_SESSION_MAX_HOURS': '10'})
    assert (policy.idle_seconds, policy.absolute_seconds) == (HOUR, 10 * HOUR)
    default = SessionPolicy.from_environment({})
    assert (default.idle_seconds, default.absolute_seconds) == (8 * HOUR, 12 * HOUR)
    for idle, absolute in [('9', '8'), ('0.1', '8'), ('8', '200'), ('eight', '12')]:
        with pytest.raises(SystemExit):
            SessionPolicy.from_environment({'MODU_SESSION_IDLE_HOURS': idle, 'MODU_SESSION_MAX_HOURS': absolute})
