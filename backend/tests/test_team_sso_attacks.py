"""Company sign-in reviewed as an attacker would: forged tokens, confused keys, borrowed sessions, redirects."""
import base64
import hashlib
import hmac
import json
import random
import time
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

from backend import team_server, team_sso
from backend.team_sso import SsoRefused, check_claims, safe_next, verify_signature
from backend.tests.test_team_server import ORIGIN, PASSWORD, login
from backend.tests.test_team_sso import browser, build, csrf, idp, link, provider_answer, sign_in, team  # noqa: F401

ISSUER = "https://idp.plant.test"
CONFIG = dict(issuer=ISSUER, client_id="vision-server")
HASH = {"256": hashes.SHA256, "384": hashes.SHA384, "512": hashes.SHA512}
CURVE = {"ES256": (ec.SECP256R1, "P-256", 32), "ES384": (ec.SECP384R1, "P-384", 48),
         "ES512": (ec.SECP521R1, "P-521", 66)}


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def number(value, size=None):
    return b64(value.to_bytes(size or (value.bit_length() + 7) // 8, "big"))


@pytest.fixture(scope="module")
def keys():
    made = {"rsa": rsa.generate_private_key(65537, 2048), "other": rsa.generate_private_key(65537, 2048),
            "weak": rsa.generate_private_key(65537, 1024)}
    made.update({name: ec.generate_private_key(curve()) for name, (curve, _, _) in CURVE.items()})
    return made


def jwk(key, kid=None, **more):
    public = key.public_key().public_numbers()
    if isinstance(key, rsa.RSAPrivateKey):
        value = dict(kty="RSA", n=number(public.n), e=number(public.e))
    else:
        name, size = next((n, s) for curve, n, s in CURVE.values() if isinstance(key.curve, curve))
        value = dict(kty="EC", crv=name, x=number(public.x, size), y=number(public.y, size))
    if kid:
        value["kid"] = kid
    return dict(value, **more)


def claims(**changes):
    now = int(time.time())
    return dict(dict(iss=ISSUER, sub="subject-kim", aud="vision-server", iat=now, exp=now + 300, nonce="n-1"),
                **changes)


def sign(key, algorithm, payload=None, header=None, raw=None):
    """A compact JWS as a provider would write it; `raw` replaces the signature bytes."""
    head = dict(alg=algorithm, typ="JWT")
    head.update(header or {})
    signing = b64(json.dumps(head).encode()) + "." + b64(json.dumps(claims() if payload is None else payload).encode())
    if raw is None:
        digest = HASH[algorithm[2:]]()
        if algorithm.startswith("ES"):
            r, s = decode_dss_signature(key.sign(signing.encode(), ec.ECDSA(digest)))
            size = CURVE[algorithm][2]
            raw = r.to_bytes(size, "big") + s.to_bytes(size, "big")
        elif algorithm.startswith("PS"):
            raw = key.sign(signing.encode(), padding.PSS(padding.MGF1(digest), digest.digest_size), digest)
        else:
            raw = key.sign(signing.encode(), padding.PKCS1v15(), digest)
    return signing + "." + b64(raw)


def refused(token, published):
    with pytest.raises(SsoRefused) as caught:
        verify_signature(token, published)
    assert caught.value.code == "sso_failed"


@pytest.mark.parametrize("algorithm", ["RS256", "RS384", "RS512", "PS256", "PS384", "PS512"])
def test_rsa_tokens_from_a_published_key_are_accepted(keys, algorithm):
    assert verify_signature(sign(keys["rsa"], algorithm), [jwk(keys["rsa"], "k1")])["sub"] == "subject-kim"
    refused(sign(keys["other"], algorithm), [jwk(keys["rsa"], "k1")])


@pytest.mark.parametrize("algorithm", sorted(CURVE))
def test_elliptic_curve_tokens_need_the_curve_of_their_algorithm(keys, algorithm):
    token = sign(keys[algorithm], algorithm)
    assert verify_signature(token, [jwk(keys[algorithm])])["aud"] == "vision-server"
    for other in sorted(set(CURVE) - {algorithm}):
        refused(token, [jwk(keys[other])])
        # the header names another curve's algorithm for the same key
        refused(sign(keys[algorithm], algorithm, header=dict(alg=other)), [jwk(keys[algorithm])])
    # ASN.1 signatures, swapped halves, zeros and short signatures are not ECDSA signatures of this token
    head, body, signature = token.split(".")
    raw = base64.urlsafe_b64decode(signature + "==")
    half = len(raw) // 2
    der = keys[algorithm].sign(f"{head}.{body}".encode(), ec.ECDSA(HASH[algorithm[2:]]()))
    for forged in (der, raw[half:] + raw[:half], bytes(len(raw)), raw[:-1], raw + b"\0"):
        refused(f"{head}.{body}.{b64(forged)}", [jwk(keys[algorithm])])


def test_unsigned_tokens_are_refused_in_every_spelling(keys):
    published = [jwk(keys["rsa"], "k1")]
    payload = b64(json.dumps(claims()).encode())
    for spelling in ("none", "None", "NONE", "nOnE", "", None, 0, ["RS256"], {"alg": "RS256"}, "RS256 ", "rs256"):
        head = b64(json.dumps(dict(alg=spelling, typ="JWT", kid="k1")).encode())
        for signature in ("", "AA", b64(b"\0" * 256)):
            refused(f"{head}.{payload}.{signature}", published)
    refused(b64(b'{"typ":"JWT"}') + "." + payload + ".AA", published)  # no algorithm at all


@pytest.mark.parametrize("algorithm", ["HS256", "HS384", "HS512"])
def test_a_published_public_key_is_never_an_hmac_secret(keys, algorithm):
    """Algorithm confusion: the attacker signs with HMAC using what everyone can download."""
    public = keys["rsa"].public_key()
    numbers = public.public_numbers()
    secrets = [public.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo),
               public.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.PKCS1),
               public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo),
               numbers.n.to_bytes(256, "big"), json.dumps(jwk(keys["rsa"], "k1")).encode()]
    head = b64(json.dumps(dict(alg=algorithm, typ="JWT", kid="k1")).encode())
    payload = b64(json.dumps(claims(sub="subject-admin")).encode())
    for secret in secrets:
        mac = hmac.new(secret, f"{head}.{payload}".encode(), getattr(hashlib, "sha" + algorithm[2:])).digest()
        token = f"{head}.{payload}.{b64(mac)}"
        refused(token, [jwk(keys["rsa"], "k1")])
        # even when the key set itself carries a symmetric entry
        refused(token, [jwk(keys["rsa"], "k1"), dict(kty="oct", kid="k1", k=b64(secret), alg=algorithm)])


def test_key_selection_follows_the_published_set_only(keys):
    k1, k2 = jwk(keys["rsa"], "k1"), jwk(keys["other"], "k2")
    token = sign(keys["rsa"], "RS256", header=dict(kid="k1"))
    assert verify_signature(token, [k2, k1])
    # a key id the provider does not publish, or another key's id
    refused(sign(keys["rsa"], "RS256", header=dict(kid="retired")), [k1, k2])
    refused(sign(keys["rsa"], "RS256", header=dict(kid="k2")), [k1, k2])
    for unusual in (7, ["k1"], {"kid": "k1"}, None):
        refused(sign(keys["rsa"], "RS256", header=dict(kid=unusual)), [k1, k2])
    # without a key id every published signing key is tried, nothing else
    assert verify_signature(sign(keys["other"], "RS256"), [k1, k2])
    refused(sign(keys["weak"], "RS256"), [k1, k2])
    # encryption keys, keys pinned to another algorithm, weak keys and malformed entries are not used
    refused(token, [jwk(keys["rsa"], "k1", use="enc")])
    refused(token, [jwk(keys["rsa"], "k1", alg="PS256")])
    refused(sign(keys["rsa"], "PS256", header=dict(kid="k1")), [jwk(keys["rsa"], "k1", alg="RS256")])
    refused(sign(keys["weak"], "RS256", header=dict(kid="w")), [jwk(keys["weak"], "w")])
    refused(token, ["k1", None, 3, dict(kty="RSA", kid="k1"), dict(kty="RSA", kid="k1", n=5, e="AQAB"),
                    dict(kty="RSA", kid="k1", n="!!", e="AQAB"), dict(kty="EC", kid="k1", crv="P-256", x="AA", y="AA")])
    refused(token, [])


def test_keys_named_inside_the_token_are_never_trusted(keys):
    """The attacker signs with their own key and ships it, or a link to it, in the header."""
    attacker = keys["other"]
    chain = [base64.b64encode(attacker.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).decode()]
    for header in (dict(jwk=jwk(attacker, "k1"), kid="k1"), dict(jku="https://127.0.0.1:9/keys", kid="k1"),
                   dict(x5u="https://127.0.0.1:9/cert", kid="k1"), dict(x5c=chain, kid="k1"), dict(jwk=jwk(attacker))):
        refused(sign(attacker, "RS256", claims(sub="subject-admin"), header), [jwk(keys["rsa"], "k1")])
    # extensions this server does not understand are refused rather than ignored
    refused(sign(keys["rsa"], "RS256", header=dict(crit=["b64"], b64=False)), [jwk(keys["rsa"])])
    refused(sign(keys["rsa"], "RS256", header=dict(crit=[])), [jwk(keys["rsa"])])


def test_malformed_tokens_are_refused_without_any_other_error(keys):
    published = [jwk(keys["rsa"], "k1")]
    good = sign(keys["rsa"], "RS256", header=dict(kid="k1"))
    head, body, signature = good.split(".")
    array, text = b64(b"[1]"), b64(b'"RS256"')
    for token in (None, 7, b"a.b.c", "", "..", "a.b", "a.b.c.d", good + ".", "." + good, good + "=", good + "\n",
                  " " + good, f"{head}=.{body}.{signature}", f"{head}.{body}.{signature}==", f"{head}.{body}.",
                  f"{head}..{signature}", f"{array}.{body}.{signature}", f"{text}.{body}.{signature}",
                  f"{head}.{array}.{signature}", f"{head}.{b64(b'not json')}.{signature}",
                  f"{head}.{body}.{signature}A", f"{head}.{body}.{signature[:-2]}", f"{head}.{body}.{signature}é",
                  f"{head}.{body}+.{signature}", f"{head}.{body}.{signature.replace('-', '+').replace('_', '/')}x",
                  f"{b64(b'[' * 5000)}.{body}.{signature}", good + "A" * 20000):
        refused(token, published)
    # any changed character of the signed part, and any re-encoded payload, is another token
    shuffled = random.Random(20261212)
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
    for _ in range(300):
        position = shuffled.randrange(len(good))
        if good[position] == ".":
            continue
        changed = good[:position] + shuffled.choice(alphabet.replace(good[position], "")) + good[position + 1:]
        try:
            accepted = verify_signature(changed, published)
        except SsoRefused:
            continue
        # base64url leaves unused bits in the last character of a segment; the decoded token must be the same
        assert position in (len(head) - 1, len(head) + len(body), len(good) - 1), position
        assert accepted == json.loads(base64.urlsafe_b64decode(body + "=="))
    forged = b64(json.dumps(claims(sub="subject-admin")).encode())
    refused(f"{head}.{forged}.{signature}", published)


def claims_refused(changes, config=CONFIG, nonce="n-1", now=None, remove=()):
    payload = claims(**changes)
    for name in remove:
        payload.pop(name)
    with pytest.raises(SsoRefused) as caught:
        check_claims(payload, config, nonce, now)
    assert caught.value.code == "sso_failed"


def test_issuer_audience_and_authorized_party():
    assert check_claims(claims(), CONFIG, "n-1")["sub"] == "subject-kim"
    for issuer in (ISSUER + "/", ISSUER + ".elsewhere.test", ISSUER.replace("https", "http"), ISSUER.upper(),
                   [ISSUER], None, "", ISSUER + "?x", "https://idp.plant.test@elsewhere.test"):
        claims_refused(dict(iss=issuer))
    claims_refused({}, remove=["iss"])
    for audience in ("another-client", "vision-server ", "Vision-Server", ["another-client"], [], None, 7,
                     dict(client="vision-server"), ["vision-server", 7], [["vision-server"]]):
        claims_refused(dict(aud=audience))
    claims_refused({}, remove=["aud"])
    # issued to another client that lists this server as one audience
    claims_refused(dict(aud=["vision-server", "another-client"]))
    claims_refused(dict(aud=["vision-server", "another-client"], azp="another-client"))
    claims_refused(dict(azp="another-client"))
    claims_refused(dict(aud=["vision-server"], azp=None))
    assert check_claims(claims(aud=["vision-server", "another-client"], azp="vision-server"), CONFIG, "n-1")
    assert check_claims(claims(aud=["vision-server"], azp="vision-server"), CONFIG, "n-1")


def test_validity_period_allows_only_the_stated_clock_difference():
    now, skew = 1_800_000_000, team_sso.CLOCK_SKEW
    valid = dict(iat=now - 10, exp=now + 300)
    assert check_claims(claims(**valid), CONFIG, "n-1", now)
    assert check_claims(claims(iat=now - 400, exp=now - skew + 1), CONFIG, "n-1", now)
    claims_refused(dict(iat=now - 400, exp=now - skew), now=now)
    claims_refused(dict(iat=now - 86400, exp=now - 3600), now=now)
    assert check_claims(claims(iat=now + skew, exp=now + 300), CONFIG, "n-1", now)
    claims_refused(dict(iat=now + skew + 1, exp=now + 300), now=now)
    assert check_claims(claims(nbf=now + skew, **valid), CONFIG, "n-1", now)
    claims_refused(dict(nbf=now + skew + 1, **valid), now=now)
    for name in ("exp", "iat"):
        claims_refused(valid, now=now, remove=[name])
        for value in (str(now + 300), True, None, float("nan"), float("inf"), [now + 300], {}):
            claims_refused(dict(valid, **{name: value}), now=now)
    claims_refused(dict(valid, nbf="soon"), now=now)


def test_nonce_and_subject():
    for nonce in ("n-2", "", "N-1", "n-1 ", None, 1, ["n-1"], "n-1\0", "한글 nonce", "n-\udcff"):
        claims_refused(dict(nonce=nonce))
    claims_refused({}, remove=["nonce"])
    claims_refused({}, nonce="한글 nonce")  # the stored value differs: refused, never an error
    for subject in ("", None, 7, ["subject-kim"], "s" * 256, "subject\0kim", "subject\nkim"):
        claims_refused(dict(sub=subject))
    claims_refused({}, remove=["sub"])
    assert check_claims(claims(sub="s" * 255), CONFIG, "n-1")


def test_return_paths_stay_on_this_server():
    for unsafe in ("//elsewhere.test/x", "///elsewhere.test", "/\\elsewhere.test", "\\\\elsewhere.test",
                   "https://elsewhere.test", "http:/elsewhere.test", "javascript:alert(1)", "elsewhere.test", "",
                   None, 7, "/%2F%2Felsewhere.test", "/%2f/elsewhere.test", "/%5Celsewhere.test",
                   "/a//elsewhere.test", "/./api/session/logout", "/../api/v2/projects", "/a/../api/session/users",
                   "/%2e%2e/api/session/users", "/%2E/api", "/api", "/api/", "/api/session/users", "/API/v2/projects",
                   "/Api?x=1", "/\t/elsewhere.test", "/x\r\nSet-Cookie: a=b", "/x\0", "/x‮", "/" + "x" * 512):
        assert safe_next(unsafe) == "/", unsafe
    for safe in ("/", "/admin/users", "/p/abcd1234/data?tag=a%2Fb&view=line#top", "/p/abcd1234/operate?view=line",
                 "/apiary", "/help/quality?from=/api/x", "/p/abcd1234/result/"):
        assert safe_next(safe) == safe


def pending(app):
    with app.state.accounts._db() as db:
        return db.execute("SELECT count(*) FROM sso_pending").fetchone()[0]


def identities(app):
    with app.state.accounts._db() as db:
        return [tuple(row) for row in db.execute("SELECT subject, user_id FROM external_identities")]


def test_linking_needs_the_password_again(team, idp):
    """A session left open, or taken over, cannot add another way into the account."""
    app, client = team
    headers = login(client, "member")
    for body in ({"next": "/"}, {"next": "/", "password": ""}, {"next": "/", "password": "not-the-password"}):
        answer = client.post("/api/session/sso/link", json=body, headers=headers)
        assert answer.status_code == 422 and "authorization_url" not in answer.text
    assert client.post("/api/session/sso/link", json={"next": "/", "password": "not-the-password"},
                       headers=headers).json()["code"] == "invalid_current_password"
    assert pending(app) == 0 and identities(app) == []
    # wrong answers count towards the account's lockout, as at sign-in
    for _ in range(10):
        client.post("/api/session/sso/link", json={"next": "/", "password": "not-the-password"}, headers=headers)
    locked = client.post("/api/session/sso/link", json={"next": "/", "password": PASSWORD}, headers=headers)
    assert locked.status_code == 429 and locked.json()["code"] == "rate_limited"
    assert pending(app) == 0
    # without the browser's request token the link cannot be started at all
    assert client.post("/api/session/sso/link", json={"next": "/", "password": PASSWORD},
                       headers={"Origin": ORIGIN}).status_code == 403
    assert client.post("/api/session/sso/link", json={"next": "/", "password": PASSWORD},
                       headers=dict(headers, Origin="https://elsewhere.test")).status_code == 403


@pytest.mark.parametrize("ended", ["logout", "revoked", "disabled", "password_reset"])
def test_a_link_completes_only_in_the_session_that_asked(team, idp, ended):
    app, client = team
    headers = login(client, "member")
    member_id = client.get("/api/session/me").json()["id"]
    started = client.post("/api/session/sso/link", json={"next": "/admin", "password": PASSWORD}, headers=headers)
    url = started.json()["authorization_url"]
    admin = browser(app)
    admin_headers = login(admin, "admin")
    if ended == "logout":
        # the flow cookie stays in the browser; only the session ends
        assert client.post("/api/session/logout", headers=headers).is_success
    elif ended == "revoked":
        other = browser(app)
        assert other.post("/api/session/logout?everywhere=true", headers=login(other, "member")).is_success
    elif ended == "disabled":
        assert admin.patch(f"/api/session/users/{member_id}", json={"disabled": True}, headers=admin_headers).is_success
        assert admin.patch(f"/api/session/users/{member_id}", json={"disabled": False}, headers=admin_headers).is_success
    else:
        assert admin.put(f"/api/session/users/{member_id}/password", json={"password": "harbour lamp seven violet"},
                         headers=admin_headers).is_success
    finished = provider_answer(client, idp, url, "intruder")
    assert finished.headers["location"] == "/admin?sso_error=sso_expired"
    assert not any(c.startswith("__Host-mv-session=") and "max-age=0" not in c.lower()
                   for c in finished.headers.get_list("set-cookie"))
    assert identities(app) == []
    assert sign_in(browser(app), idp, "intruder").headers["location"] == "/?sso_error=sso_not_linked"


def test_linking_replaces_the_session_and_sign_in_never_adopts_a_planted_one(team, idp):
    app, client = team
    headers = login(client, "member")
    before = client.cookies["__Host-mv-session"]
    assert link(client, headers, idp, "kim").headers["location"] == "/admin?sso=linked"
    after = client.cookies["__Host-mv-session"]
    assert after != before and client.get("/api/session/me").json()["username"] == "member"
    stale = browser(app)
    stale.cookies.set("__Host-mv-session", before)
    assert stale.get("/api/session/me").status_code == 401
    # session fixation: a cookie value the attacker knows is in the browser before the person signs in
    victim = browser(app)
    victim.cookies.set("__Host-mv-session", "known-to-the-attacker")
    victim.cookies.set("__Host-mv-csrf", "known-to-the-attacker")
    signed = sign_in(victim, idp, "kim")
    assert signed.headers["location"] == "/"
    issued = [c.split(";")[0].split("=", 1)[1] for c in signed.headers.get_list("set-cookie")
              if c.startswith("__Host-mv-session=")]
    assert len(issued) == 1 and issued[0] not in ("known-to-the-attacker", before, after) and len(issued[0]) >= 60
    attacker = browser(app)
    attacker.cookies.set("__Host-mv-session", "known-to-the-attacker")
    assert attacker.get("/api/session/me").status_code == 401
    # two sign-ins of the same person never share a session
    again = sign_in(browser(app), idp, "kim")
    assert again.headers.get_list("set-cookie") and issued[0] not in "".join(again.headers.get_list("set-cookie"))


def test_another_persons_state_or_code_cannot_be_injected(team, idp):
    """The attacker completes sign-in at the provider and hands the victim the callback link."""
    app, client = team
    link(client, login(client, "member"), idp, "kim")
    attacker, victim = browser(app), browser(app)
    started = attacker.get("/api/session/sso/start", follow_redirects=False)
    query = {k: v[0] for k, v in parse_qs(urlsplit(started.headers["location"]).query).items()}
    answer = httpx.get(idp.issuer + "/approve", params=dict(query, user="kim"), verify=str(idp.cert),
                       follow_redirects=False)
    callback = urlsplit(answer.headers["location"])
    # the victim's browser has no attempt of its own, or one with another state
    assert victim.get(callback.path + "?" + callback.query, follow_redirects=False).headers["location"] == (
        "/?sso_error=sso_expired")
    victim.get("/api/session/sso/start", follow_redirects=False)
    assert victim.get(callback.path + "?" + callback.query, follow_redirects=False).headers["location"] == (
        "/?sso_error=sso_expired")
    assert victim.get("/api/session/me").status_code == 401
    # the attempt was used up by the first try, also for the browser that started it
    assert attacker.get(callback.path + "?" + callback.query, follow_redirects=False).headers["location"] == (
        "/?sso_error=sso_expired")
    # a code obtained for one attempt does not complete another (the provider checks the PKCE verifier)
    one, two = browser(app), browser(app)
    first = one.get("/api/session/sso/start", follow_redirects=False).headers["location"]
    second = two.get("/api/session/sso/start", follow_redirects=False).headers["location"]
    first_query = {k: v[0] for k, v in parse_qs(urlsplit(first).query).items()}
    second_query = {k: v[0] for k, v in parse_qs(urlsplit(second).query).items()}
    assert first_query["code_challenge"] != second_query["code_challenge"]
    assert len(first_query["code_challenge"]) == 43 and first_query["code_challenge_method"] == "S256"
    assert len({first_query["state"], second_query["state"], first_query["nonce"], second_query["nonce"]}) == 4
    code = parse_qs(urlsplit(httpx.get(idp.issuer + "/approve", params=dict(first_query, user="kim"),
                                       verify=str(idp.cert), follow_redirects=False).headers["location"]).query)["code"][0]
    swapped = two.get("/api/session/sso/callback", params=dict(code=code, state=second_query["state"]),
                      follow_redirects=False)
    assert swapped.headers["location"] == "/?sso_error=sso_failed"
    assert two.get("/api/session/me").status_code == 401
    request = idp.token_requests[-1]
    assert request["redirect_uri"] == ORIGIN + "/api/session/sso/callback" and len(request["code_verifier"]) >= 43


def test_the_redirect_address_comes_from_the_installation_not_the_request(team, idp):
    app, client = team
    for headers in ({"Host": "elsewhere.test"}, {"X-Forwarded-Host": "elsewhere.test", "X-Forwarded-Proto": "http"},
                    {"Forwarded": "host=elsewhere.test"}, {"Origin": "https://elsewhere.test"}):
        started = browser(app).get("/api/session/sso/start", headers=headers, follow_redirects=False)
        query = parse_qs(urlsplit(started.headers["location"]).query)
        assert query["redirect_uri"] == [ORIGIN + "/api/session/sso/callback"]
        assert urlsplit(started.headers["location"]).netloc == urlsplit(idp.issuer).netloc


def test_key_rotation_is_followed_and_cannot_be_used_to_flood_the_provider(team, idp):
    app, client = team
    link(client, login(client, "member"), idp, "kim")
    provider = app.state.sso.provider
    assert sign_in(browser(app), idp, "kim").headers["location"] == "/"
    fetched = idp.jwks_requests
    assert sign_in(browser(app), idp, "kim").headers["location"] == "/" and idp.jwks_requests == fetched
    idp.rotate()
    # the cached set is fresh: one failed sign-in, and the provider is not asked again within half a minute
    assert sign_in(browser(app), idp, "kim").headers["location"] == "/?sso_error=sso_failed"
    assert idp.jwks_requests == fetched
    provider.keys_at -= 31
    assert sign_in(browser(app), idp, "kim").headers["location"] == "/"
    assert idp.jwks_requests == fetched + 1
    # tokens naming unknown keys ask the provider at most once in that time
    provider.keys_at -= 31
    for _ in range(5):
        idp.tamper = "unknown_kid"
        assert sign_in(browser(app), idp, "kim").headers["location"] == "/?sso_error=sso_failed"
    assert idp.jwks_requests == fetched + 2


def test_a_provider_without_s256_is_not_used(tmp_path, monkeypatch, idp):
    idp.challenge_methods = ["plain"]
    app, client = build(tmp_path, monkeypatch, idp)
    started = client.get("/api/session/sso/start", params={"next": "/admin"}, follow_redirects=False)
    assert started.headers["location"] == "/admin?sso_error=sso_unavailable"
    assert pending(app) == 0


def test_requested_accounts_cannot_borrow_a_name_or_become_the_first_account(tmp_path, monkeypatch, idp):
    monkeypatch.setenv("MODU_OIDC_USERNAME_CLAIM", "email")
    app, client = build(tmp_path, monkeypatch, idp, mode="approve")
    address = "@".join(("chief", "plant.test"))
    # an address the provider has not verified is not proposed as the login name
    idp.extra_claims = dict(email=address, email_verified=False)
    assert sign_in(client, idp, "newcomer").headers["location"] == "/?sso_error=sso_pending_approval"
    idp.extra_claims = dict(email=address)
    assert sign_in(client, idp, "second").headers["location"] == "/?sso_error=sso_pending_approval"
    idp.extra_claims = dict(email=address, email_verified="true")
    assert sign_in(client, idp, "third").headers["location"] == "/?sso_error=sso_pending_approval"
    names = {u["username"] for u in app.state.accounts.users()}
    assert address not in names and len([n for n in names if n.startswith("sso-")]) == 3
    idp.extra_claims = dict(email=address, email_verified=True)
    assert sign_in(client, idp, "fourth").headers["location"] == "/?sso_error=sso_pending_approval"
    assert address in {u["username"] for u in app.state.accounts.users()}
    # the same address again from another identity does not reach that account
    assert sign_in(client, idp, "fifth").headers["location"] == "/?sso_error=sso_username_taken"
    # nor a name that differs from a local account only by letter case
    for name in ("Admin", "MEMBER"):
        idp.extra_claims = dict(email="@".join((name, "plant.test")), email_verified=True)
        monkeypatch.setitem(app.state.sso.config, "username_claim", "preferred_username")
        assert sign_in(client, idp, name).headers["location"] == "/?sso_error=sso_username_taken"
    assert all(not u["administrator"] and u["disabled"] for u in app.state.accounts.users()
               if u["username"] not in ("admin", "member"))
    # every request is recorded; none of them signed anyone in
    assert client.get("/api/session/me").status_code == 401


def test_company_sign_in_never_creates_the_first_account_or_an_administrator(tmp_path, monkeypatch, idp):
    app, client = build(tmp_path, monkeypatch, idp, mode="approve")
    with app.state.accounts._db() as db:
        db.execute("DELETE FROM users")
    assert sign_in(client, idp, "first").headers["location"] == "/?sso_error=sso_not_linked"
    assert app.state.accounts.users() == []
    app.state.accounts.bootstrap("admin", PASSWORD)
    # with no enabled administrator nobody could approve: still no request
    with app.state.accounts._db() as db:
        db.execute("UPDATE users SET disabled=1")
    assert sign_in(client, idp, "first").headers["location"] == "/?sso_error=sso_not_linked"
    with app.state.accounts._db() as db:
        db.execute("UPDATE users SET disabled=0")
    idp.tamper = "admin_claim"
    idp.extra_claims = dict(administrator=1, is_admin=True, role="administrator", groups=["admin"])
    assert sign_in(client, idp, "first").headers["location"] == "/?sso_error=sso_pending_approval"
    admin = browser(app)
    headers = login(admin, "admin")
    created = next(u for u in admin.get("/api/session/users").json()["users"] if u["username"] == "first")
    # approval enables the account and nothing else; the request cannot carry a role
    refused_patch = admin.patch(f"/api/session/users/{created['id']}", json={"disabled": False, "administrator": True},
                                headers=headers)
    assert refused_patch.status_code == 422
    assert admin.patch(f"/api/session/users/{created['id']}", json={"disabled": False}, headers=headers).is_success
    assert sign_in(client, idp, "first").headers["location"] == "/"
    me = client.get("/api/session/me").json()
    assert (me["username"], me["administrator"]) == ("first", 0)
    own = csrf(client)
    assert client.get("/api/session/users").json()["code"] == "forbidden"
    assert client.post("/api/session/users", json=dict(username="helper", password="harbour lamp seven violet",
                                                       administrator=True), headers=own).json()["code"] == "forbidden"
    assert client.patch(f"/api/session/users/{me['id']}", json={"disabled": False}, headers=own).json()["code"] == (
        "forbidden")
    assert client.put(f"/api/session/users/{me['id']}/password", json={"password": "harbour lamp seven violet"},
                      headers=own).json()["code"] == "forbidden"
    admin_id = admin.get("/api/session/me").json()["id"]
    assert client.delete(f"/api/session/users/{admin_id}/sso", headers=own).json()["code"] == "forbidden"
    assert [u["username"] for u in app.state.accounts.users() if u["administrator"]] == ["admin"]


def test_one_address_cannot_fill_the_pending_attempts(team, idp, monkeypatch):
    app, client = team
    # Keep the listener's attempts in one minute without freezing the event loop or session expiry.
    monkeypatch.setattr(team_server, "time", SimpleNamespace(monotonic=lambda: 90.0, time=time.time))
    for _ in range(30):
        assert urlsplit(browser(app).get("/api/session/sso/start", follow_redirects=False).headers["location"]
                        ).netloc == urlsplit(idp.issuer).netloc
    assert pending(app) == 30
    held = client.get("/api/session/sso/start", params={"next": "/admin/users"}, follow_redirects=False)
    assert held.status_code == 303 and held.headers["location"] == "/admin/users?sso_error=sso_busy"
    unsafe = client.get("/api/session/sso/start", params={"next": "//elsewhere.test"}, follow_redirects=False)
    assert unsafe.headers["location"] == "/?sso_error=sso_busy"
    assert pending(app) == 30 and not held.headers.get_list("set-cookie")
    # password sign-in is not held back by it
    login(browser(app), "member")


def audit_reasons(app, event):
    with app.state.accounts._db() as db:
        rows = db.execute("SELECT * FROM permission_audit WHERE action=? ORDER BY seq", (event,)).fetchall()
    return [json.loads(row["details"]).get("reason") for row in rows if row["decision"] == "denied"]


def test_linking_asks_the_provider_to_authenticate_again_and_plain_sign_in_does_not(team, idp):
    app, client = team
    started = client.post("/api/session/sso/link", json={"next": "/", "password": PASSWORD},
                          headers=login(client, "member"))
    query = parse_qs(urlsplit(started.json()["authorization_url"]).query)
    assert query["prompt"] == ["login"] and query["max_age"] == [str(team_sso.LINK_MAX_AGE)]
    plain = parse_qs(urlsplit(browser(app).get("/api/session/sso/start", follow_redirects=False)
                              .headers["location"]).query)
    assert "prompt" not in plain and "max_age" not in plain


def test_an_open_provider_session_cannot_be_linked_without_authenticating_again(team, idp):
    """Someone left signed in at the provider: the next person at that PC links that identity to their account."""
    app, client = team
    # The provider remembers an earlier sign-in of "kim" in this browser and ignores prompt=login.
    idp.sessions["kim"] = int(time.time()) - 3600
    idp.ignore_reauthentication = True
    refused = link(client, login(client, "member"), idp, "kim")
    assert refused.headers["location"] == "/admin?sso_error=sso_reauthentication_required"
    assert identities(app) == [] and idp.approvals[-1]["prompt"] == "login"
    assert audit_reasons(app, "identity.link")[-1] == "reauthentication_missing"
    # The session that asked is still the member's; nothing was replaced or created.
    assert client.get("/api/session/me").json()["sso_linked"] is False
    # A provider that honours the request authenticates again and the link completes.
    idp.ignore_reauthentication = False
    assert link(client, csrf(client), idp, "kim").headers["location"] == "/admin?sso=linked"
    assert idp.sessions["kim"] >= time.time() - 5


@pytest.mark.parametrize("tamper", ["no_auth_time", "stale_auth_time", "future_auth_time", "text_auth_time"])
def test_a_link_needs_a_fresh_auth_time_in_the_signed_token(team, idp, tamper):
    app, client = team
    headers = login(client, "member")
    idp.tamper = tamper
    refused = link(client, headers, idp, "kim")
    assert refused.headers["location"] == "/admin?sso_error=sso_reauthentication_required"
    assert identities(app) == []
    assert client.get("/api/session/me").json()["sso_linked"] is False


def test_auth_time_is_compared_with_the_moment_linking_started():
    started = 1_000_000.0
    team_sso.check_reauthentication({"auth_time": started + 5}, started, now=started + 30)
    team_sso.check_reauthentication({"auth_time": started - team_sso.CLOCK_SKEW}, started, now=started + 30)
    for claims, now in [
        ({}, started + 30),
        ({"auth_time": True}, started + 30),
        ({"auth_time": float("nan")}, started + 30),
        ({"auth_time": float("inf")}, started + 30),
        ({"auth_time": None}, started + 30),
        # authenticated before linking began, even by a little more than the clock difference
        ({"auth_time": started - team_sso.CLOCK_SKEW - 1}, started + 30),
        # a token that claims an authentication in the future
        ({"auth_time": started + 30 + team_sso.CLOCK_SKEW + 1}, started + 30),
        # the person took longer than max_age at the provider: the code was issued for an old authentication
        ({"auth_time": started}, started + team_sso.LINK_MAX_AGE + team_sso.CLOCK_SKEW + 1),
    ]:
        with pytest.raises(SsoRefused) as refused:
            team_sso.check_reauthentication(claims, started, now=now)
        assert refused.value.code == "sso_reauthentication_required"


def test_plain_sign_in_does_not_need_a_fresh_authentication(team, idp):
    """Signing in to an account already linked rides on the provider's own session policy."""
    app, client = team
    link(client, login(client, "member"), idp, "kim")
    idp.ignore_reauthentication = True
    idp.sessions["kim"] = int(time.time()) - 3600
    assert sign_in(browser(app), idp, "kim").headers["location"] == "/"


def test_the_linked_identity_label_is_shown_and_cannot_carry_control_characters(team, idp):
    app, client = team
    link(client, login(client, "member"), idp, "kim")
    assert client.get("/api/session/me").json()["sso_identity"] == "kim"
    admin = browser(app)
    headers = login(admin, "admin")
    rows = {u["username"]: u for u in admin.get("/api/session/users").json()["users"]}
    assert rows["member"]["sso_identity"] == "kim" and rows["admin"]["sso_identity"] is None
    # A verified e-mail is preferred; an unverified one is never shown as the identity.
    idp.extra_claims = {"email": "kim@plant.test", "email_verified": False}
    sign_in(browser(app), idp, "kim")
    rows = {u["username"]: u for u in admin.get("/api/session/users").json()["users"]}
    assert rows["member"]["sso_identity"] == "kim"
    idp.extra_claims = {"email": "kim@plant.test", "email_verified": True}
    sign_in(browser(app), idp, "kim")
    rows = {u["username"]: u for u in admin.get("/api/session/users").json()["users"]}
    assert rows["member"]["sso_identity"] == "kim@plant.test"
    # Control characters (direction overrides, new lines) are removed and the label is bounded.
    idp.extra_claims = {"email": "‮evil\nname@plant.test" + "x" * 300, "email_verified": True}
    sign_in(browser(app), idp, "kim")
    rows = {u["username"]: u for u in admin.get("/api/session/users").json()["users"]}
    label = rows["member"]["sso_identity"]
    assert label.startswith("evilname@plant.test") and len(label) == team_sso.LABEL_LENGTH
    assert not any(ord(ch) < 32 or ch == "‮" for ch in label)
    # Unlinking forgets the label with the identity.
    member_id = rows["member"]["id"]
    assert admin.delete(f"/api/session/users/{member_id}/sso", headers=headers).is_success
    rows = {u["username"]: u for u in admin.get("/api/session/users").json()["users"]}
    assert (rows["member"]["sso_linked"], rows["member"]["sso_identity"]) == (False, None)


def test_an_account_without_a_password_is_told_so_instead_of_asked_for_one(tmp_path, monkeypatch, idp):
    app, client = build(tmp_path, monkeypatch, idp, mode="approve")
    sign_in(client, idp, "newcomer")
    admin = browser(app)
    headers = login(admin, "admin")
    created = next(u for u in admin.get("/api/session/users").json()["users"] if u["username"] == "newcomer")
    assert created["sso_identity"] == "newcomer"
    admin.patch(f"/api/session/users/{created['id']}", json={"disabled": False}, headers=headers).raise_for_status()
    sign_in(client, idp, "newcomer")
    answer = client.post("/api/session/password", headers=csrf(client),
                         json={"current_password": "anything at all", "new_password": "harbour lamp seven violet"})
    assert answer.status_code == 409 and answer.json()["code"] == "password_not_set"
    # Once the administrator sets a temporary password, the normal change works and checks the current one.
    admin.put(f"/api/session/users/{created['id']}/password", json={"password": "meadow copper nine"},
              headers=headers).raise_for_status()
    member = browser(app)
    member.post("/api/session/login", headers={"Origin": ORIGIN},
                json={"username": "newcomer", "password": "meadow copper nine"}).raise_for_status()
    wrong = member.post("/api/session/password", headers=csrf(member),
                        json={"current_password": "anything at all", "new_password": "harbour lamp seven violet"})
    assert wrong.json()["code"] == "invalid_current_password"


def test_pending_attempts_from_an_older_version_are_discarded(tmp_path, monkeypatch, idp):
    """A table without the start time cannot check a link; its rows (at most ten minutes old) are dropped."""
    app, _ = build(tmp_path, monkeypatch, idp)
    with app.state.accounts._db() as db:
        db.execute("DROP TABLE sso_pending")
        db.execute("""CREATE TABLE sso_pending(state_hash TEXT PRIMARY KEY, nonce TEXT NOT NULL,
            verifier TEXT NOT NULL, browser_hash TEXT NOT NULL, link_user TEXT, next TEXT NOT NULL,
            expires REAL NOT NULL, session_hash TEXT)""")
        db.execute("INSERT INTO sso_pending VALUES('s','n','v','b','u','/',?,'h')", (time.time() + 600,))
        db.execute("ALTER TABLE sso_accounts RENAME TO sso_accounts_new")
        db.execute("""CREATE TABLE sso_accounts(user_id TEXT PRIMARY KEY, origin TEXT NOT NULL,
            approved INTEGER NOT NULL, password_login INTEGER NOT NULL, at REAL NOT NULL)""")
        db.execute("DROP TABLE sso_accounts_new")
        db.execute("INSERT INTO sso_accounts VALUES('kept','requested',1,0,0)")
    again = team_sso.SingleSignOn(app.state.accounts, app.state.sso.config, app.state.sso.policy, app.state.sso.provider)
    with app.state.accounts._db() as db:
        assert db.execute("SELECT count(*) FROM sso_pending").fetchone()[0] == 0
        assert "started" in {r["name"] for r in db.execute("PRAGMA table_info(sso_pending)")}
        kept = db.execute("SELECT * FROM sso_accounts WHERE user_id='kept'").fetchone()
    assert (kept["approved"], kept["password_login"], kept["label"]) == (1, 0, None)
    assert again.details(["kept"])["kept"]["password_login"] is False
