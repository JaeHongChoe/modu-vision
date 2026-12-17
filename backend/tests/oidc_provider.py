"""A local OpenID Connect provider stub for tests. It signs whatever identity the tester types.

    python -m backend.tests.oidc_provider --out DIR --client-id ID --client-secret SECRET --redirect-uri URI

Writes DIR/port, DIR/cert.pem (trust this as the provider CA) and serves, over HTTPS on 127.0.0.1:
discovery, a JWKS with one RSA key, an authorization page with a sign-in form, and a token endpoint
that checks the client secret, redirect URI and PKCE verifier before issuing an RS256 ID token.
`tamper` (in-process use) changes one property of the next ID token to test the relying party;
`extra_claims` are added to every token and `rotate()` replaces the signing key.

The stub keeps a provider session per user: a second sign-in reuses the earlier `auth_time` unless the
request says `prompt=login` or its `max_age` has passed. `ignore_reauthentication` makes it ignore both,
as a careless provider would. Every approved request is kept in `approvals`.
"""
import argparse
import base64
import hashlib
import html
import json
import secrets
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from backend.tests.mail_listener import self_signed


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def integer(value):
    return b64(value.to_bytes((value.bit_length() + 7) // 8, "big"))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, status, body=b"", content_type="application/json", headers=()):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for name, value in headers:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def json(self, value, status=200):
        self.send(status, json.dumps(value).encode())

    def do_GET(self):
        stub, url = self.server, urlsplit(self.path)
        query = {k: v[0] for k, v in parse_qs(url.query).items()}
        if url.path == "/.well-known/openid-configuration":
            base = stub.issuer
            self.json(dict(issuer=base, authorization_endpoint=base + "/authorize", token_endpoint=base + "/token",
                           jwks_uri=base + "/jwks", response_types_supported=["code"],
                           subject_types_supported=["public"], id_token_signing_alg_values_supported=["RS256"],
                           code_challenge_methods_supported=stub.challenge_methods,
                           token_endpoint_auth_methods_supported=["client_secret_basic", "client_secret_post"]))
        elif url.path == "/jwks":
            stub.jwks_requests += 1
            numbers = stub.key.public_key().public_numbers()
            self.json(dict(keys=[dict(kty="RSA", use="sig", alg="RS256", kid=stub.kid,
                                      n=integer(numbers.n), e=integer(numbers.e))]))
        elif url.path == "/authorize":
            if query.get("client_id") != stub.client_id or query.get("redirect_uri") != stub.redirect_uri:
                self.send(400, "잘못된 클라이언트 요청입니다.".encode(), "text/plain; charset=utf-8")
                return
            hidden = "".join(f'<input type="hidden" name="{html.escape(k)}" value="{html.escape(v)}">'
                             for k, v in query.items())
            again = "<p>다시 로그인하십시오 (prompt=login)</p>" if query.get("prompt") == "login" else ""
            page = f"""<!doctype html><html lang="ko"><meta charset="utf-8"><title>시험용 신원 제공자</title>
<form method="get" action="/approve"><h1>시험용 신원 제공자</h1>{again}{hidden}
<label>사용자 <input name="user" autocomplete="off"></label>
<button type="submit" name="decision" value="allow">로그인</button>
<button type="submit" name="decision" value="deny">취소</button></form></html>"""
            self.send(200, page.encode(), "text/html; charset=utf-8")
        elif url.path == "/approve":
            redirect = query.get("redirect_uri")
            if redirect != stub.redirect_uri:
                self.send(400, b"bad redirect")
                return
            if query.get("decision") == "deny":
                target = redirect + "?" + urlencode(dict(error="access_denied", state=query.get("state", "")))
            else:
                code = secrets.token_urlsafe(24)
                stub.approvals.append(dict(query))
                user, now = query.get("user", ""), int(time.time())
                remembered = stub.sessions.get(user)
                max_age = query.get("max_age", "")
                fresh = remembered is None or (not stub.ignore_reauthentication and (
                    query.get("prompt") == "login" or (max_age.isdecimal() and now - remembered > int(max_age))))
                auth_time = now if fresh else remembered
                stub.sessions[user] = auth_time
                stub.codes[code] = dict(user=user, nonce=query.get("nonce"), auth_time=auth_time,
                                        challenge=query.get("code_challenge"), redirect=redirect, at=time.time())
                target = redirect + "?" + urlencode(dict(code=code, state=query.get("state", "")))
            self.send(302, headers=[("Location", target)])
        else:
            self.send(404)

    def do_POST(self):
        stub = self.server
        if urlsplit(self.path).path != "/token":
            self.send(404)
            return
        form = {k: v[0] for k, v in parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode()).items()}
        auth = self.headers.get("Authorization", "")
        client, secret = form.get("client_id"), form.get("client_secret")
        if auth.startswith("Basic "):
            client, _, secret = base64.b64decode(auth[6:]).decode().partition(":")
        stub.token_requests.append(dict(form, basic=auth.startswith("Basic ")))
        if client != stub.client_id or secret != stub.client_secret:
            self.json(dict(error="invalid_client"), 401)
            return
        grant = stub.codes.pop(form.get("code", ""), None)
        verifier = form.get("code_verifier", "")
        if (grant is None or grant["redirect"] != form.get("redirect_uri")
                or b64(hashlib.sha256(verifier.encode()).digest()) != grant["challenge"]):
            self.json(dict(error="invalid_grant"), 400)
            return
        self.json(dict(access_token=secrets.token_urlsafe(16), token_type="Bearer", expires_in=300,
                       id_token=stub.id_token(grant)))


class OidcProvider(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, directory, client_id, client_secret, redirect_uri, port=0, host="localhost"):
        super().__init__(("127.0.0.1", port), Handler)
        self.cert, key = self_signed(Path(directory))
        tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(self.cert, key)
        self.socket = tls.wrap_socket(self.socket, server_side=True)
        # host: "127.0.0.1" puts the provider on a different site from a relying party on localhost
        self.issuer = f"https://{host}:{self.server_address[1]}"
        self.client_id, self.client_secret, self.redirect_uri = client_id, client_secret, redirect_uri
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.kid = secrets.token_hex(4)
        self.codes = {}
        self.token_requests = []
        self.tamper = None
        self.extra_claims = {}
        self.challenge_methods = ["S256"]
        self.jwks_requests = 0
        self.sessions = {}
        self.approvals = []
        self.ignore_reauthentication = False

    def rotate(self):
        """Replace the signing key, as a provider does on its schedule."""
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.kid = secrets.token_hex(4)

    def id_token(self, grant):
        user, now = grant["user"], int(time.time())
        claims = dict(iss=self.issuer, sub="subject-" + user, aud=self.client_id, iat=now, exp=now + 300,
                      nonce=grant["nonce"], preferred_username=user, name=f"시험 {user}",
                      auth_time=grant.get("auth_time", now))
        claims.update(self.extra_claims)
        header = dict(alg="RS256", typ="JWT", kid=self.kid)
        tamper, self.tamper = self.tamper, None
        if tamper == "audience":
            claims["aud"] = "another-client"
        elif tamper == "issuer":
            claims["iss"] = "https://forged.invalid"
        elif tamper == "expired":
            claims["exp"] = now - 600
        elif tamper == "nonce":
            claims["nonce"] = "replayed"
        elif tamper == "other_party":
            claims["azp"] = "another-client"
        elif tamper == "shared_audience":
            claims["aud"] = [self.client_id, "another-client"]
        elif tamper == "unknown_kid":
            header["kid"] = "retired"
        elif tamper == "no_auth_time":
            del claims["auth_time"]
        elif tamper == "stale_auth_time":
            claims["auth_time"] = now - 3600
        elif tamper == "future_auth_time":
            claims["auth_time"] = now + 3600
        elif tamper == "text_auth_time":
            claims["auth_time"] = str(now)
        elif tamper == "admin_claim":
            claims.update(groups=["administrators"], roles=["admin"], administrator=True)
        if tamper == "none":
            header = dict(alg="none", typ="JWT")
        signing = f"{b64(json.dumps(header).encode())}.{b64(json.dumps(claims).encode())}"
        if tamper == "none":
            return signing + "."
        signature = self.key.sign(signing.encode(), padding.PKCS1v15(), hashes.SHA256())
        if tamper == "signature":
            signature = bytes([signature[0] ^ 1]) + signature[1:]
        if tamper == "foreign_key":
            other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            signature = other.sign(signing.encode(), padding.PKCS1v15(), hashes.SHA256())
        return signing + "." + b64(signature)

    def __enter__(self):
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc):
        self.shutdown()
        self.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--client-id", required=True)
    parser.add_argument("--client-secret", required=True)
    parser.add_argument("--redirect-uri", required=True)
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--host", default="localhost", choices=["localhost", "127.0.0.1"])
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with OidcProvider(out, args.client_id, args.client_secret, args.redirect_uri, args.port, args.host) as stub:
        (out / "port").write_text(str(stub.server_address[1]))
        threading.Event().wait()
