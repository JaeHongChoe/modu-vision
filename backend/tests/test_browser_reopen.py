"""Row S182: what a browser keeps when it is closed and opened again, and what the server says when the token that
every changing request needs is missing or belongs to another sign-in."""
import re

import pytest
from fastapi.testclient import TestClient

from backend.tests.test_team_server import ORIGIN, PASSWORD, login, team  # noqa: F401

SESSION, CSRF = '__Host-mv-session', '__Host-mv-csrf'
PROJECT = {'name': 'Team', 'task': 'classification'}


def reopened(app, client):
    """A closed and reopened browser: the cookies that were given a lifetime are there, the others are gone."""
    other = TestClient(app, base_url=ORIGIN)
    for cookie in client.cookies.jar:
        if not cookie.discard:
            other.cookies.jar.set_cookie(cookie)
    return other


def headers_of(client):
    """What the page sends: the token it reads from the cookie, if there is one."""
    token = client.cookies.get(CSRF)
    return {'Origin': ORIGIN, **({'X-CSRF-Token': token} if token else {})}


def lifetimes(response):
    found = {}
    for line in response.headers.get_list('set-cookie'):
        name = line.split('=', 1)[0]
        age = re.search(r'max-age=(\d+)', line, re.I)
        found[name] = age and int(age[1])
        if name in (SESSION, CSRF):
            flags = line.lower()
            assert all(flag in flags for flag in ('secure', 'samesite=strict', 'path=/')) and 'domain=' not in flags
            assert ('httponly' in flags) == (name == SESSION)
    return found[SESSION], found[CSRF]


def test_a_reopened_browser_goes_on_working_and_signs_out(team):  # noqa: F811
    app, client = team
    login(client, 'member')
    again = reopened(app, client)
    assert again.get('/api/session/me?optional=1').json()['username'] == 'member'
    made = again.post('/api/v2/projects', headers=headers_of(again), json=PROJECT)
    assert made.status_code == 201, made.text
    assert again.post('/api/session/logout', headers=headers_of(again)).status_code == 200
    assert again.get('/api/v2/projects').status_code == 401


def test_both_cookies_live_equally_long_wherever_they_are_set(team):  # noqa: F811
    app, client = team
    signed_in = client.post('/api/session/login', headers={'Origin': ORIGIN},
                            json={'username': 'member', 'password': PASSWORD})
    headers = {'Origin': ORIGIN, 'X-CSRF-Token': signed_in.json()['csrf_token']}
    renewed = client.post('/api/session/renew', headers=headers, json={'password': PASSWORD})
    assert renewed.status_code == 200, renewed.text
    limit = 12 * 3600
    for response in (signed_in, renewed):
        session, token = lifetimes(response)
        assert session == token and limit - 60 < session <= limit
    ended = client.post('/api/session/logout', headers=headers_of(client))
    assert ended.status_code == 200 and lifetimes(ended) == (0, 0)


@pytest.mark.parametrize('token', [None, 'of-another-sign-in'])
def test_without_the_token_the_answer_is_to_sign_in_again(team, token):  # noqa: F811
    app, client = team
    login(client, 'member')
    client.cookies.delete(CSRF)
    if token:
        client.cookies.set(CSRF, token, domain='team.test', path='/')
    for method, path, body in [('POST', '/api/v2/projects', PROJECT), ('POST', '/api/session/activity', {}),
                               ('POST', '/api/session/logout?everywhere=true', None)]:
        refused = client.request(method, path, headers=headers_of(client), json=body)
        assert refused.status_code == 403, (path, refused.text)
        assert refused.headers['x-session-end'] == 'missing' and refused.json()['code'] == 'session_expired'
    assert client.get('/api/v2/projects').json()['items'] == []
    # A page opened in this state is told that nobody is signed in, instead of showing work it cannot save.
    assert client.get('/api/session/me?optional=1').json() is None
    assert client.get('/api/session/me').json()['username'] == 'member'


@pytest.mark.parametrize('token', [None, 'of-another-sign-in'])
def test_signing_out_needs_no_token_but_still_the_servers_own_page(team, token):  # noqa: F811
    app, client = team
    login(client, 'member')
    held = client.cookies.get(SESSION)
    extra = {'X-CSRF-Token': token} if token else {}
    for origin in ({}, {'Origin': 'https://elsewhere.test'}, {'Origin': 'http://team.test'}, {'Origin': 'null'}):
        assert client.post('/api/session/logout', headers={**origin, **extra}).status_code == 403
        assert client.get('/api/session/me').status_code == 200
    ended = client.post('/api/session/logout', headers={'Origin': ORIGIN, **extra})
    assert ended.status_code == 200 and lifetimes(ended) == (0, 0)
    client.cookies.set(SESSION, held, domain='team.test', path='/')
    assert client.get('/api/session/me').status_code == 401


def test_the_form_cookie_alone_restores_neither_reading_nor_writing(team):  # noqa: F811
    app, client = team
    login(client, 'member')
    client.cookies.delete(SESSION)
    again = reopened(app, client)
    headers = headers_of(again)
    assert 'X-CSRF-Token' in headers
    assert again.get('/api/session/me?optional=1').json() is None
    assert again.get('/api/v2/projects').status_code == 401
    for path in ('/api/v2/projects', '/api/session/logout'):
        refused = again.post(path, headers=headers, json=PROJECT)
        assert refused.status_code == 401 and refused.headers['x-session-end'] == 'missing'
