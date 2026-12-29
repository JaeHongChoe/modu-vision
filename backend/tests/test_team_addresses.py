"""The addresses people may open the team server at: those the administrator gave, each as its own origin, no other."""
import hashlib
import re
import socket
import sqlite3
import ssl
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.team_server import link_first, make_app, own_address
from backend.tests.oidc_provider import OidcProvider
from backend.tests.test_acceptance_route_matrix import release  # noqa: F401  (fixture)
from backend.tests.test_installer_first_day import certificate_text, free_port, run, site  # noqa: F401
from backend.tests.test_team_server import PASSWORD

NAME = 'https://vision.test:8443'
NUMBER = 'https://192.0.2.10:8443'
GIVEN = (NAME, NUMBER)
# Neighbours of a given address: another machine, another port, the name without its port, a longer name, http, a file.
STRANGERS = ('https://192.0.2.11:8443', 'https://192.0.2.10:9443', 'https://192.0.2.10', 'https://vision.test.evil.test:8443',
             'https://evil.test', 'http://192.0.2.10:8443', 'null', NUMBER + '/', NAME + ', ' + NUMBER)
WHO = {'username': 'member', 'password': PASSWORD}


@pytest.fixture
def build(tmp_path):
    def make(origin=GIVEN, **kwargs):
        dist = tmp_path / 'dist'
        (dist / 'assets').mkdir(parents=True, exist_ok=True)
        (dist / 'index.html').write_text('frontend', encoding='utf-8')
        app = make_app(tmp_path, dist, origin, **kwargs)
        if not app.state.accounts.users(limit=1):
            app.state.accounts.bootstrap('admin', PASSWORD)
            app.state.accounts.create_user('member', PASSWORD)
        return app
    return make


def sign_in(client, origin):
    return client.post('/api/session/login', json=WHO, headers={'Origin': origin} if origin else {})


@pytest.mark.parametrize('address', GIVEN)
def test_each_given_address_signs_in_and_writes_as_itself(build, address):
    client = TestClient(build(), base_url=address)
    answer = sign_in(client, address)
    assert answer.status_code == 200, answer.text
    session, csrf = answer.headers.get_list('set-cookie')[:2]
    assert 'samesite=strict' in session.lower() and 'domain=' not in session.lower()
    headers = {'Origin': address, 'X-CSRF-Token': answer.json()['csrf_token']}
    assert client.post('/api/session/activity', headers=headers).status_code == 200
    created = client.post('/api/v2/projects', headers=headers, json={'name': 'A', 'task': 'classification'})
    assert created.status_code == 201, created.text


@pytest.mark.parametrize('address', GIVEN)
@pytest.mark.parametrize('origin', (None, *STRANGERS))
def test_an_address_that_was_not_given_is_refused_and_named(build, address, origin):
    client = TestClient(build(), base_url=address)
    refused = sign_in(client, origin)
    assert refused.status_code == 403 and 'set-cookie' not in refused.headers
    body = refused.json()
    assert body['code'] == 'address_not_allowed' and body['details'] == {'addresses': [*GIVEN]}
    assert body['message'].startswith('이 주소로는 로그인할 수 없습니다. 관리자가 설정한 주소로 접속하십시오') and NAME in body['message']

    csrf = sign_in(client, address).json()['csrf_token']
    headers = {'X-CSRF-Token': csrf, **({'Origin': origin} if origin else {})}
    for path in ('/api/session/activity', '/api/v2/projects'):
        answer = client.post(path, headers=headers, json={'name': 'B', 'task': 'classification'})
        assert (answer.status_code, answer.json()['code']) == (403, 'address_not_allowed'), path
    assert client.get('/api/v2/projects').json()['items'] == []


def test_the_server_reached_by_another_address_does_not_take_that_address(build):
    """Reaching the port is not enough: what the browser calls itself (Host and Origin alike) widens nothing."""
    for stranger in STRANGERS[:5]:
        client = TestClient(build(), base_url=stranger)
        assert sign_in(client, stranger).json()['code'] == 'address_not_allowed'


def test_a_page_at_one_address_cannot_act_on_another(build):
    app = build()
    name = TestClient(app, base_url=NAME)
    assert sign_in(name, NUMBER).json()['code'] == 'address_unconfirmed'
    csrf = sign_in(name, NAME).json()['csrf_token']
    crossed = name.post('/api/v2/projects', headers={'Origin': NUMBER, 'X-CSRF-Token': csrf},
                        json={'name': 'B', 'task': 'classification'})
    assert (crossed.status_code, crossed.json()['code']) == (403, 'address_unconfirmed')
    # The token is still compared with the session on every write, at every address.
    for token in ({}, {'X-CSRF-Token': 'x' * 43}):
        assert name.post('/api/session/activity', headers={'Origin': NAME, **token}).status_code == 403


def test_plain_http_is_refused_at_every_address(build):
    for address in GIVEN:
        client = TestClient(build(), base_url=address.replace('https', 'http'))
        assert sign_in(client, address).json()['code'] == 'address_unconfirmed'


def test_one_address_keeps_its_rule_behind_a_proxy_that_hides_the_host(build):
    client = TestClient(build(NAME, behind_proxy=True), base_url='https://127.0.0.1:18765')
    assert sign_in(client, NAME).status_code == 200
    assert sign_in(client, NUMBER).json()['details'] == {'addresses': [NAME]}


@pytest.mark.parametrize('given, sent', [
    ('https://Vision.Test:8443', 'https://vision.test:8443'), ('https://vision.test:443', 'https://vision.test'),
    ('https://192.0.2.10:8443', NUMBER), ('https://[2001:DB8:0::1]:8443', 'https://[2001:db8::1]:8443')])
def test_an_address_is_kept_the_way_a_browser_sends_it(given, sent):
    assert own_address(given) == sent


@pytest.mark.parametrize('text', ['http://vision.test', 'https://', 'https://*', 'https://*.test', 'https://vision.test/',
                                  'https://vision.test/a', 'https://a@vision.test', 'https://vision.test?x', 'null', '*',
                                  'https://vision.test:99999', 'https://1.2.3', 'https://a,b', 'https://a b', ''])
def test_what_is_not_one_exact_address_is_not_accepted(text):
    with pytest.raises(ValueError):
        own_address(text)


def test_the_address_for_links_is_the_first_unless_another_is_given():
    assert link_first((NAME, NUMBER, NAME)) == GIVEN
    assert link_first(GIVEN, NUMBER) == (NUMBER, NAME)
    with pytest.raises(ValueError, match='--link-origin'):
        link_first(GIVEN, STRANGERS[0])


def test_the_command_line_stops_on_a_wrong_address(tmp_path):
    (tmp_path / 'data').mkdir()
    reply = subprocess.run([sys.executable, '-m', 'backend.team_server', 'serve', '--data', str(tmp_path / 'data'),
                            '--origin', NAME, '--origin', 'https://*', '--cert', 'x', '--key', 'y'],
                           cwd=Path(__file__).parents[2], capture_output=True, text=True, timeout=120)
    assert reply.returncode != 0 and 'exact public HTTPS origin' in reply.stderr


def test_company_sign_in_from_another_address_goes_to_the_main_one(build, tmp_path, monkeypatch):
    folder = tmp_path / 'idp'
    folder.mkdir()
    secret = tmp_path / 'client-secret'
    secret.write_text('fixture\n')
    with OidcProvider(folder, 'vision-server', 'fixture', NAME + '/api/session/sso/callback') as idp:
        for key, value in dict(MODU_OIDC_ISSUER=idp.issuer, MODU_OIDC_CLIENT_ID='vision-server',
                               MODU_OIDC_CLIENT_SECRET_FILE=str(secret), MODU_OIDC_CA_FILE=str(idp.cert)).items():
            monkeypatch.setenv(key, value)
        app = build()
        start = '/api/session/sso/start'
        moved = TestClient(app, base_url=NUMBER).get(start, params={'next': '/p/1?a=b'}, follow_redirects=False)
        assert moved.status_code == 303 and 'set-cookie' not in moved.headers
        assert moved.headers['location'] == NAME + start + '?next=%2Fp%2F1%3Fa%3Db'
        outside = TestClient(app, base_url=NUMBER).get(start, params={'next': '//evil.test'}, follow_redirects=False)
        assert outside.headers['location'] == NAME + start + '?next=%2F'
        # The main address, and a host this server was not told about (a proxy), go to the provider as before.
        for host in (NAME, 'https://127.0.0.1:18765'):
            sent = TestClient(app, base_url=host).get(start, follow_redirects=False)
            assert sent.headers['location'].startswith(idp.issuer), host
        client = TestClient(app, base_url=NUMBER)
        csrf = sign_in(client, NUMBER).json()['csrf_token']
        link = client.post('/api/session/sso/link', json={'password': PASSWORD, 'next': '/'},
                           headers={'Origin': NUMBER, 'X-CSRF-Token': csrf})
        assert (link.status_code, link.json()['code'], link.json()['details']) == (409, 'sso_main_address', {'address': NAME})


# --- the installer ----------------------------------------------------------------------------------------------------

def entries(path):
    text = certificate_text(path).split('Subject Alternative Name')[1].split('\n')[1]
    return {part.strip() for part in text.split(',')}


def thumbprint(path):
    return hashlib.sha1(ssl.PEM_cert_to_DER_cert(path.read_text())).hexdigest().upper()


def tls_of(site):
    return Path(site[1]['MV_DATA']) / 'tls'


def unit_of(site):
    return (Path(site[1]['XDG_CONFIG_HOME']) / 'systemd/user/modu-team.service').read_text()


def register(site, *addresses, port, extra=('--self-signed',)):
    given = [part for address in addresses for part in ('--origin', f'https://{address}:{port}')]
    return run(site, 'install-service', '--host', '0.0.0.0', '--port', port, *given, *extra, '--no-start')


def test_the_installer_takes_every_address_and_names_each_in_the_certificate(site):
    reply = run(site, 'install', extra={'MV_TLS': 'self-signed', 'MV_ADDRESSES': 'vision.test, 192.0.2.10'})
    assert reply.returncode == 0, reply.stderr
    assert entries(tls_of(site) / 'server.crt') == {'DNS:vision.test', 'IP Address:192.0.2.10', 'DNS:localhost',
                                                    'IP Address:127.0.0.1'}
    assert ('deploy/install-service --host 0.0.0.0 --port 8443 --origin https://vision.test:8443 '
            '--origin https://192.0.2.10:8443\n') in reply.stdout
    for wrong in ('https://vision.test', 'vision.test/a', '*'):
        refused = run(site, 'install', extra={'MV_ADDRESSES': wrong})
        assert refused.returncode == 2 and 'MV_ADDRESSES' in refused.stderr


def test_an_address_added_later_reaches_the_service_and_the_certificate(site):
    run(site, 'install').check_returncode()
    port, tls = free_port(), tls_of(site)
    register(site, 'vision.test', port=port).check_returncode()
    first = (tls / 'server.crt').read_bytes()
    again = register(site, 'vision.test', port=port)
    assert again.returncode == 0 and (tls / 'server.crt').read_bytes() == first and len(list(tls.iterdir())) == 2

    added = register(site, 'vision.test', '192.0.2.10', port=port)
    assert added.returncode == 0, added.stderr
    assert f' --origin https://vision.test:{port} --origin https://192.0.2.10:{port} --cert ' in unit_of(site)
    assert {'DNS:vision.test', 'IP Address:192.0.2.10'} <= entries(tls / 'server.crt')
    kept, = tls.glob('server.crt.*')
    assert kept.read_bytes() == first and sorted(file.name for file in tls.iterdir()) == ['server.crt', kept.name, 'server.key']
    assert (tls / 'server.key').stat().st_mode & 0o777 == 0o600
    assert f'Remove-Item Cert:\\LocalMachine\\Root\\{thumbprint(kept)}' in added.stdout
    assert '경고: 인증서에' not in added.stderr

    # The former address is gone from the service as soon as it is not given any more.
    register(site, '192.0.2.10', port=port).check_returncode()
    assert 'vision.test' not in re.search('ExecStart=.*', unit_of(site)).group()


def test_the_address_for_links_is_a_value_of_its_own(site):
    given = {'MV_ADDRESSES': 'vision.test 192.0.2.10'}
    refused = run(site, 'install', extra={**given, 'MV_LINK_ADDRESS': '192.0.2.1'})
    assert refused.returncode == 2 and 'MV_LINK_ADDRESS' in refused.stderr
    reply = run(site, 'install', extra={**given, 'MV_LINK_ADDRESS': '192.0.2.10'})
    assert ' --origin https://192.0.2.10:8443 --link-origin https://192.0.2.10:8443\n' in reply.stdout, reply.stderr
    port = free_port()
    first = register(site, 'vision.test', '192.0.2.10', port=port)
    assert f'링크에 쓰는 주소: https://vision.test:{port} ' in first.stdout and '--link-origin' not in unit_of(site)
    link = f'https://192.0.2.10:{port}'
    other = register(site, 'vision.test', '192.0.2.10', port=port, extra=('--self-signed', '--link-origin', link))
    assert f'링크에 쓰는 주소: {link} ' in other.stdout, other.stderr
    assert f' --origin {link} --link-origin {link} --cert ' in unit_of(site)
    wrong = register(site, 'vision.test', port=port, extra=('--self-signed', '--link-origin', link))
    assert wrong.returncode == 2 and '--link-origin' in wrong.stderr


@pytest.mark.parametrize('given, link, code, said', [
    ('vision.test, 192.0.2.10', '', 0, ('접속 주소: vision.test 192.0.2.10', '링크에 쓸 주소: vision.test ')),
    ('vision.test 192.0.2.10', '192.0.2.10', 0, ('링크에 쓸 주소: 192.0.2.10 ',)),
    ('vision.test', '192.0.2.10', 1, ('실패', '192.0.2.10')),
    ('https://vision.test', '', 1, ('실패',)),
    ('', '192.0.2.10', 1, ('실패', 'MV_ADDRESSES')),
    ('', '', 0, ('주의', 'MV_ADDRESSES')),
])
def test_the_check_before_the_installation_names_the_address_for_links(given, link, code, said):
    root = Path(__file__).parents[2]
    reply = subprocess.run(['bash', 'deploy/check-addresses'], cwd=root, capture_output=True, text=True, timeout=30,
                           env={'PATH': '/usr/bin:/bin', 'MV_ADDRESSES': given, 'MV_LINK_ADDRESS': link})
    assert reply.returncode == code and all(text in reply.stdout for text in said), reply.stdout
    assert 'deploy/check-addresses || failed=1' in (root / 'deploy/check-prerequisites').read_text()


def test_an_issued_certificate_is_kept_and_the_missing_address_is_named(site):
    run(site, 'install').check_returncode()
    port, tls = free_port(), tls_of(site)
    tls.mkdir(mode=0o700)

    def openssl(*args):
        subprocess.run(['openssl', *map(str, args)], check=True, capture_output=True, cwd=tls)
    openssl('req', '-x509', '-newkey', 'rsa:2048', '-nodes', '-subj', '/CN=authority', '-keyout', '../ca.key', '-out', '../ca.crt')
    openssl('req', '-newkey', 'rsa:2048', '-nodes', '-subj', '/CN=vision.test', '-keyout', 'server.key', '-out', '../server.csr')
    (tls.parent / 'names').write_text('subjectAltName=DNS:vision.test\n')
    openssl('x509', '-req', '-in', '../server.csr', '-CA', '../ca.crt', '-CAkey', '../ca.key', '-CAcreateserial',
            '-extfile', '../names', '-out', 'server.crt')
    issued = (tls / 'server.crt').read_bytes()
    for extra in ((), ('--self-signed',)):
        reply = register(site, 'vision.test', '192.0.2.10', port=port, extra=extra)
        assert reply.returncode == 0, reply.stderr
        warning = next(line for line in reply.stderr.splitlines() if '경고: 인증서에' in line)
        assert '192.0.2.10' in warning and 'vision.test' not in warning
        assert (tls / 'server.crt').read_bytes() == issued
    assert '경고: 인증서에' not in register(site, 'vision.test', port=port).stderr


@pytest.mark.parametrize('origin', ['http://vision.test', 'https://vision.test/', 'https://*', 'vision.test',
                                    'https://vision.test --behind-proxy', 'https://a\nExecStartPre=/bin/true'])
def test_the_service_installer_refuses_what_is_not_an_address(site, origin):
    run(site, 'install').check_returncode()
    refused = run(site, 'install-service', '--origin', 'https://vision.test', '--origin', origin, '--port', free_port(),
                  '--self-signed', '--no-start')
    assert refused.returncode == 2 and '--origin' in refused.stderr
    assert not (Path(site[1]['XDG_CONFIG_HOME']) / 'systemd').exists() and not tls_of(site).exists()


# --- what trusting the certificate gives away ---------------------------------------------------------------------------

def openssl(folder, *args, check=True):
    return subprocess.run(['openssl', *map(str, args)], check=check, capture_output=True, text=True, cwd=folder)


def former_kind(tls, names='DNS:vision.test,IP:192.0.2.10,DNS:localhost,IP:127.0.0.1'):
    """The command of deploy/self-signed-cert before this change."""
    tls.mkdir(parents=True, exist_ok=True, mode=0o700)
    openssl(tls, 'req', '-x509', '-newkey', 'rsa:3072', '-nodes', '-days', '365', '-subj', '/CN=vision.test',
            '-addext', 'subjectAltName=' + names, '-keyout', 'server.key', '-out', 'server.crt')


def forged(tls, folder):
    """A certificate for another site, signed with the server's key."""
    folder.mkdir(exist_ok=True)
    openssl(folder, 'req', '-newkey', 'rsa:2048', '-nodes', '-subj', '/CN=bank.test', '-keyout', 'bank.key', '-out', 'bank.csr')
    (folder / 'names').write_text('basicConstraints=CA:FALSE\nsubjectAltName=DNS:bank.test\n')
    openssl(folder, 'x509', '-req', '-in', 'bank.csr', '-CA', tls / 'server.crt', '-CAkey', tls / 'server.key',
            '-set_serial', '7', '-days', '30', '-extfile', 'names', '-out', 'bank.crt')
    return folder / 'bank.crt', folder / 'bank.key'


def shakes_hands(trusted, pair, name):
    """A TLS connection as the line PC's client makes it: the certificate given as the one trusted file."""
    listener = socket.create_server(('127.0.0.1', 0))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(*map(str, pair))

    def serve():
        try:
            with listener, context.wrap_socket(listener.accept()[0], server_side=True) as peer:
                peer.recv(1)
        except OSError:
            pass
    thread = threading.Thread(target=serve, daemon=True)
    thread.start()
    client = ssl.create_default_context(cafile=str(trusted))
    try:
        with client.wrap_socket(socket.create_connection(listener.getsockname(), 10), server_hostname=name) as sock:
            sock.sendall(b'.')
            return 'accepted'
    except ssl.SSLCertVerificationError as error:
        return error.verify_message
    finally:
        thread.join(10)


def test_the_certificate_is_a_leaf_that_signs_nothing(site):
    run(site, 'self-signed-cert', '--name', 'vision.test', '--name', '192.0.2.10').check_returncode()
    tls, folder = tls_of(site), site[2] / 'forged'
    text = certificate_text(tls / 'server.crt')
    assert text.count('Basic Constraints: critical') == 1 and 'CA:FALSE' in text and 'CA:TRUE' not in text
    assert re.search(r'Extended Key Usage: *\n *TLS Web Server Authentication\n', text)
    assert 'Certificate Sign' not in text
    own = (tls / 'server.crt', tls / 'server.key')
    for name in ('vision.test', '192.0.2.10', 'localhost', '127.0.0.1'):
        assert shakes_hands(own[0], own, name) == 'accepted', name
    assert 'mismatch' in shakes_hands(own[0], own, 'bank.test')
    bank = forged(tls, folder)
    assert openssl(folder, 'verify', '-CAfile', own[0], bank[0], check=False).returncode != 0
    assert shakes_hands(own[0], bank, 'bank.test') != 'accepted'


def test_the_former_kind_did_sign_for_other_sites(site):
    """The control of the test above: the same forged certificate is believed where the former kind is trusted."""
    tls, folder = tls_of(site), site[2] / 'forged'
    former_kind(tls)
    bank = forged(tls, folder)
    assert openssl(folder, 'verify', '-CAfile', tls / 'server.crt', bank[0], check=False).returncode == 0


def test_an_update_replaces_the_former_kind_and_says_what_each_pc_needs(site):
    tls = tls_of(site)
    former_kind(tls)
    old, old_key = (tls / 'server.crt').read_bytes(), (tls / 'server.key').read_bytes()
    print_of_old = thumbprint(tls / 'server.crt')
    # deploy/upgrade announces it before the service stops ...
    precheck = subprocess.run([sys.executable, 'backend/team_upgrade_precheck.py', site[1]['MV_DATA']],
                              cwd=Path(__file__).parents[2], capture_output=True, text=True, timeout=120)
    assert precheck.returncode == 0 and '자체 서명 인증서 교체 예정' in precheck.stderr
    # ... and then runs deploy/install of the new version.
    reply = run(site, 'install')
    assert reply.returncode == 0, reply.stderr
    assert entries(tls / 'server.crt') == {'DNS:vision.test', 'IP Address:192.0.2.10', 'DNS:localhost', 'IP Address:127.0.0.1'}
    assert 'CA:FALSE' in certificate_text(tls / 'server.crt')
    assert f'Remove-Item Cert:\\LocalMachine\\Root\\{print_of_old}' in reply.stdout and '라인 PC' in reply.stdout
    assert (tls / 'server.key').read_bytes() != old_key
    former, = tls.glob('server.crt.*')
    assert former.read_bytes() == old
    assert not any(file.read_bytes() == old_key for file in tls.iterdir())
    # Once.
    present = (tls / 'server.crt').read_bytes()
    assert '새 인증서로 바꿉니다' not in run(site, 'install').stdout and (tls / 'server.crt').read_bytes() == present
    precheck = subprocess.run([sys.executable, 'backend/team_upgrade_precheck.py', site[1]['MV_DATA']],
                              cwd=Path(__file__).parents[2], capture_output=True, text=True, timeout=120)
    assert '교체 예정' not in precheck.stderr


def test_a_pair_made_elsewhere_is_never_renewed(site):
    """A company's own authority, or a certificate made by hand, keeps its key whatever it can sign."""
    tls = tls_of(site)
    former_kind(tls, 'DNS:vision.test')
    before = {file.name: file.read_bytes() for file in tls.iterdir()}
    reply = run(site, 'install')
    assert reply.returncode == 0 and '다른 사이트의 인증서에도 서명할 수 있습니다' in reply.stderr
    refused = run(site, 'self-signed-cert', '--renew')
    assert refused.returncode == 1 and '바꾸지 않았습니다' in refused.stderr
    register(site, 'vision.test', '192.0.2.10', port=free_port()).check_returncode()
    assert {file.name: file.read_bytes() for file in tls.iterdir()} == before


def test_a_failed_renewal_leaves_the_present_pair(site):
    run(site, 'self-signed-cert', '--name', 'vision.test').check_returncode()
    tls = tls_of(site)
    before = {file.name: file.read_bytes() for file in tls.iterdir()}
    failed = run(site, 'self-signed-cert', '--renew', '--name', '999.1.1.1')
    assert failed.returncode == 1 and '만들지 못했습니다' in failed.stderr
    assert {file.name: file.read_bytes() for file in tls.iterdir()} == before


def test_precheck_reports_all_three_before_refusing_upgrade(tmp_path, monkeypatch):
    former_kind(tmp_path / 'tls')
    monkeypatch.setenv('MODU_INSPECTION_ROOTS', str(tmp_path / 'state'))
    monkeypatch.setenv('XDG_CONFIG_HOME', str(tmp_path / 'config'))
    with sqlite3.connect(tmp_path / 'inspection-folders.sqlite') as db:
        db.execute('create table folders(name, input, output)')
        db.execute('insert into folders values(?, ?, null)', ('검사대', str(tmp_path / 'other')))
    reply = subprocess.run([sys.executable, 'backend/team_upgrade_precheck.py', str(tmp_path)],
                           cwd=Path(__file__).parents[2], capture_output=True, text=True, timeout=120)
    assert reply.returncode == 3
    assert f"열 수 없는 서버 폴더 | 검사대 ({tmp_path / 'other'})" in reply.stderr
    assert '시작할 수 없는 설정 | MODU_INSPECTION_ROOTS | ' + str(tmp_path / 'state') in reply.stderr
    assert '자체 서명 인증서 교체 예정' in reply.stderr


def test_every_changing_route_rejects_a_page_outside_the_list(build, release):  # noqa: F811
    from backend import release_gate
    from backend.tests.test_acceptance_route_matrix import closed, fill, served

    app = build(link_first(GIVEN, NUMBER))
    assert app.state.core.state.public_origin == NUMBER
    assert app.state.browser_origins == set(GIVEN)
    client = TestClient(app, base_url=NAME)
    csrf = sign_in(client, NAME).json()['csrf_token']
    headers = {'Origin': STRANGERS[0], 'X-CSRF-Token': csrf}
    visited = set()
    for method, template, name in served(app):
        if method in ('GET', 'HEAD', 'OPTIONS') or not template.startswith(('/api/session/', '/api/v2/')):
            continue
        path = fill(template)
        reply = client.request(method, path, headers=headers, json=WHO if path.endswith('/login') else {})
        code = release_gate.LINE_CODE if closed(name) else 'address_not_allowed'
        assert (reply.status_code, reply.json().get('code')) == (403, code), (method, path)
        visited.add(template)
    assert {'/api/session/logout', '/api/session/login', '/api/v2/projects'} <= visited
    assert any(path.startswith('/api/v2/assistant/') for path in visited)


@pytest.mark.usefixtures("opened_release")
def test_a_process_or_line_key_does_not_add_a_browser_address(build):
    app = build()
    client = TestClient(app, base_url=NAME)
    script = {'X-Vision-Token': app.state.core.state.api_token}
    projects = '/api/v2/projects'
    body = {'name': 'A', 'task': 'classification'}
    outside = {'Origin': STRANGERS[0]}
    refused = client.post(projects, json=body, headers={**script, **outside})
    assert refused.status_code == 403 and refused.json()['code'] == 'address_not_allowed'
    # Automation without a browser keeps its own authorization.
    project = client.post(projects, json=body, headers=script).json()['id']
    base = f'{projects}/{project}/'
    key = client.post(base + 'inference-keys', headers=script, json={'name': '검사대'}).json()['key']
    line = {'Authorization': f'Bearer {key}'}
    for path in ('models/12345678/infer', 'line-commissioning', 'line-answers/not-delivered'):
        refused = client.post(base + path, headers={**line, **outside})
        assert refused.status_code == 403 and refused.json()['code'] == 'address_not_allowed', path
        assert client.post(base + path, headers=line).status_code not in (401, 403), path


def test_listener_called_directly_treats_one_address_as_one_entry(build):
    from backend.team_server import COOKIE, TeamAccess

    app = build()
    core, accounts = app.state.core, app.state.accounts
    team = TeamAccess(core, core, accounts, NAME, app.state.session_policy)
    client = TestClient(team, base_url=NUMBER)
    session = accounts.login(WHO['username'], PASSWORD, transport='cookie')
    client.cookies.set(COOKIE, session['token'])
    headers = {'Origin': NAME, 'X-CSRF-Token': session['csrf_token']}
    body = {'name': 'A', 'task': 'classification'}
    assert client.post('/api/v2/projects', headers=headers, json=body).status_code == 201
    refused = client.post('/api/v2/projects', headers={**headers, 'Origin': NAME[:-1]}, json=body)
    assert refused.status_code == 403 and refused.json()['details']['addresses'] == [NAME]
