"""Sign in with the company identity provider: OpenID Connect authorization code flow with PKCE.

Installation configuration (service environment); without MODU_OIDC_ISSUER only local accounts exist:

    MODU_OIDC_ISSUER              exact issuer URL (https)
    MODU_OIDC_CLIENT_ID           client registered for this server
    MODU_OIDC_CLIENT_SECRET_FILE  file holding the client secret (confidential client)
    MODU_OIDC_NAME                button label, default "사내 계정"
    MODU_OIDC_SCOPES              default "openid profile email"
    MODU_OIDC_USERNAME_CLAIM      claim proposed as the login name of a requested account,
                                  default preferred_username
    MODU_OIDC_NEW_ACCOUNTS        link (default): only identities linked to an existing account sign in
                                  approve: an unknown identity creates a disabled member account that an
                                  administrator must enable before it can sign in
    MODU_OIDC_CA_FILE             optional company CA bundle for the provider's certificate

The redirect URI to register with the provider is <origin>/api/session/sso/callback.

Rules: the provider decides who a person is, never what they may do. Roles stay where they are:
the account's administrator flag and project roles. Sign-in never creates an administrator and never
links an identity to an existing account by matching names or e-mail addresses; a person links their
own account after signing in with its password and entering it again, in the session that asked.
Local password sign-in keeps working for every account that has one.

Linking asks the provider to authenticate the person again (`prompt=login`, `max_age`) and the ID token
must prove it: `auth_time` at or after the moment linking started and no older than `max_age`. An open
provider session in the same browser, or a provider that ignores the request, cannot attach someone
else's identity to the account. The linked identity is shown by a label taken from the token (verified
e-mail, then the proposed login name, then the display name); the label is for people, never for matching.

ID tokens are verified here with `cryptography` (no JOSE library is installed): only asymmetric
algorithms from a fixed list, only keys the provider publishes, and a key is built for the token's
algorithm or not at all. Keys named inside a token (jwk, jku, x5c, x5u) are never read.
"""
import base64
import hashlib
import hmac
import json
import logging
import math
import os
import re
import secrets
import ssl
import time
import unicodedata
from urllib.parse import urlencode, urlsplit

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
from fastapi import Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, ConfigDict, Field

PROVIDER = "company"
FLOW_COOKIE = "__Secure-mv-sso"
FLOW_PATH = "/api/session/sso"
FLOW_SECONDS = 600
PUBLIC_PATHS = {"/api/session/sign-in-options", "/api/session/sso/start", "/api/session/sso/callback"}
CLOCK_SKEW = 120
LINK_MAX_AGE = 300  # seconds since the person last entered their credentials at the provider, when linking
LABEL_LENGTH = 120
SEGMENT = re.compile(r"[A-Za-z0-9_-]+\Z")  # base64url without padding, as RFC 7515 writes it
HASHES = {"256": hashes.SHA256, "384": hashes.SHA384, "512": hashes.SHA512}
CURVES = {"ES256": ("P-256", ec.SECP256R1, 32), "ES384": ("P-384", ec.SECP384R1, 48),
          "ES512": ("P-521", ec.SECP521R1, 66)}
ALGORITHMS = {"RS256", "RS384", "RS512", "PS256", "PS384", "PS512", *CURVES}
log = logging.getLogger(__name__)


class SsoRefused(Exception):
    """A sign-in that did not complete. The code is shown to the person as a sentence."""

    def __init__(self, code, detail=""):
        super().__init__(code)
        self.code = code
        self.detail = detail
        self.next = "/"  # where the person was when the attempt started, once it is known


class SsoConfigError(ValueError):
    pass


def from_environment(origin, environ=None):
    environ = os.environ if environ is None else environ
    issuer = environ.get("MODU_OIDC_ISSUER", "").strip()
    if not issuer:
        return None
    parts = urlsplit(issuer)
    if (parts.scheme != "https" or not parts.hostname or parts.username or parts.password
            or parts.query or parts.fragment):
        raise SsoConfigError("MODU_OIDC_ISSUER must be the exact https issuer URL of the identity provider")
    client = environ.get("MODU_OIDC_CLIENT_ID", "").strip()
    if not client:
        raise SsoConfigError("MODU_OIDC_CLIENT_ID is required with MODU_OIDC_ISSUER")
    mode = environ.get("MODU_OIDC_NEW_ACCOUNTS", "link").strip().lower() or "link"
    if mode not in ("link", "approve"):
        raise SsoConfigError("MODU_OIDC_NEW_ACCOUNTS must be link or approve")
    scopes = environ.get("MODU_OIDC_SCOPES", "openid profile email").split()
    if "openid" not in scopes:
        scopes.insert(0, "openid")
    name = " ".join(environ.get("MODU_OIDC_NAME", "사내 계정").split())[:40] or "사내 계정"
    return dict(issuer=issuer, client_id=client, name=name, scopes=" ".join(scopes), new_accounts=mode,
                secret_file=environ.get("MODU_OIDC_CLIENT_SECRET_FILE", "").strip() or None,
                username_claim=environ.get("MODU_OIDC_USERNAME_CLAIM", "preferred_username").strip()
                or "preferred_username",
                ca_file=environ.get("MODU_OIDC_CA_FILE", "").strip() or None,
                redirect_uri=origin.rstrip("/") + FLOW_PATH + "/callback")


def _b64(segment):
    return base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4))


def _integer(value):
    return int.from_bytes(_b64(value), "big")


def _public_key(jwk, algorithm):
    if algorithm in CURVES:
        curve_name, curve, size = CURVES[algorithm]
        if jwk.get("kty") != "EC" or jwk.get("crv") != curve_name:
            return None
        numbers = ec.EllipticCurvePublicNumbers(_integer(jwk["x"]), _integer(jwk["y"]), curve())
        return numbers.public_key()
    if jwk.get("kty") != "RSA":
        return None
    key = rsa.RSAPublicNumbers(_integer(jwk["e"]), _integer(jwk["n"])).public_key()
    return key if 2048 <= key.key_size <= 8192 else None


def verify_signature(token, keys):
    """Verify a compact JWS against the provider's published keys; returns the decoded claims."""
    if not isinstance(token, str) or len(token) > 16384 or token.count(".") != 2:
        raise SsoRefused("sso_failed", "malformed id_token")
    head, body, signature = token.split(".")
    if not all(SEGMENT.match(part) for part in (head, body, signature)):
        raise SsoRefused("sso_failed", "malformed id_token")
    try:
        header = json.loads(_b64(head))
        claims = json.loads(_b64(body))
        raw = _b64(signature)
    except (ValueError, RecursionError):
        raise SsoRefused("sso_failed", "undecodable id_token") from None
    algorithm = header.get("alg") if isinstance(header, dict) else None
    # "none" and the HMAC family are not in the list: a published public key is never used as a secret.
    if not isinstance(algorithm, str) or algorithm not in ALGORITHMS:
        raise SsoRefused("sso_failed", f"unsupported id_token algorithm {str(algorithm)[:20]!r}")
    if "crit" in header or not isinstance(claims, dict) or not isinstance(header.get("kid", ""), str):
        raise SsoRefused("sso_failed", "unsupported id_token header")
    signed = f"{head}.{body}".encode("ascii")
    digest = HASHES[algorithm[2:]]()
    candidates = [k for k in keys if isinstance(k, dict) and k.get("use", "sig") == "sig"
                  and k.get("alg", algorithm) == algorithm
                  and ("kid" not in header or k.get("kid") == header["kid"])]
    for jwk in candidates:
        try:
            key = _public_key(jwk, algorithm)
        except (KeyError, TypeError, ValueError, AttributeError):
            continue
        if key is None:
            continue
        try:
            if algorithm in CURVES:
                size = CURVES[algorithm][2]
                if len(raw) != 2 * size:
                    continue
                der = encode_dss_signature(int.from_bytes(raw[:size], "big"), int.from_bytes(raw[size:], "big"))
                key.verify(der, signed, ec.ECDSA(digest))
            elif algorithm.startswith("PS"):
                key.verify(raw, signed, padding.PSS(padding.MGF1(digest), digest.digest_size), digest)
            else:
                key.verify(raw, signed, padding.PKCS1v15(), digest)
            return claims
        except InvalidSignature:
            continue
    raise SsoRefused("sso_failed", "id_token signature not verified")


def check_claims(claims, config, nonce, now=None):
    now = time.time() if now is None else now

    def number(name):
        value = claims.get(name)
        if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
            raise SsoRefused("sso_failed", f"id_token {name} missing")
        return value

    if claims.get("iss") != config["issuer"]:
        raise SsoRefused("sso_failed", "issuer mismatch")
    audience = claims.get("aud")
    audiences = [audience] if isinstance(audience, str) else audience if isinstance(audience, list) else []
    if config["client_id"] not in audiences or not all(isinstance(entry, str) for entry in audiences):
        raise SsoRefused("sso_failed", "audience mismatch")
    # A token issued to another client is refused even when this server is among its audiences.
    if (len(audiences) > 1 or "azp" in claims) and claims.get("azp") != config["client_id"]:
        raise SsoRefused("sso_failed", "authorized party mismatch")
    if number("exp") <= now - CLOCK_SKEW:
        raise SsoRefused("sso_failed", "id_token expired")
    if number("iat") > now + CLOCK_SKEW:
        raise SsoRefused("sso_failed", "id_token issued in the future")
    if "nbf" in claims and number("nbf") > now + CLOCK_SKEW:
        raise SsoRefused("sso_failed", "id_token not yet valid")
    # JSON may carry characters that have no UTF-8 form (lone surrogates); they compare as bytes all the same.
    if not isinstance(claims.get("nonce"), str) or not hmac.compare_digest(
            claims["nonce"].encode("utf-8", "surrogatepass"), nonce.encode("utf-8", "surrogatepass")):
        raise SsoRefused("sso_failed", "nonce mismatch")
    subject = claims.get("sub")
    if (not isinstance(subject, str) or not 1 <= len(subject) <= 255
            or any(unicodedata.category(ch).startswith("C") for ch in subject)):
        raise SsoRefused("sso_failed", "subject missing")
    return claims


class Provider:
    """The configured provider's discovery document, keys and token endpoint."""

    def __init__(self, config, transport=None):
        self.config = config
        self.transport = transport
        self.metadata = None
        self.metadata_at = 0.
        self.keys = []
        self.keys_at = 0.

    def _client(self):
        verify = ssl.create_default_context(cafile=self.config["ca_file"])
        return httpx.Client(verify=verify, timeout=httpx.Timeout(5.0), follow_redirects=False,
                            transport=self.transport, headers={"Accept": "application/json"})

    def _json(self, response):
        if response.status_code != 200 or len(response.content) > 1_000_000:
            raise SsoRefused("sso_unavailable", f"provider answered {response.status_code}")
        try:
            return response.json()
        except ValueError:
            raise SsoRefused("sso_unavailable", "provider answer is not JSON") from None

    def discover(self):
        if self.metadata and time.monotonic() - self.metadata_at < 3600:
            return self.metadata
        url = self.config["issuer"].rstrip("/") + "/.well-known/openid-configuration"
        try:
            with self._client() as client:
                document = self._json(client.get(url))
        except httpx.HTTPError as exc:
            raise SsoRefused("sso_unavailable", type(exc).__name__) from None
        if not isinstance(document, dict) or document.get("issuer") != self.config["issuer"]:
            raise SsoRefused("sso_unavailable", "discovery issuer mismatch")
        for name in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            if not isinstance(document.get(name), str) or urlsplit(document[name]).scheme != "https":
                raise SsoRefused("sso_unavailable", f"discovery {name} is not https")
        methods = document.get("code_challenge_methods_supported")
        if isinstance(methods, list) and "S256" not in methods:
            raise SsoRefused("sso_unavailable", "provider does not support PKCE S256")
        self.metadata, self.metadata_at = document, time.monotonic()
        return document

    def signing_keys(self, refresh=False):
        if self.keys and not refresh and time.monotonic() - self.keys_at < 3600:
            return self.keys
        if refresh and time.monotonic() - self.keys_at < 30:
            return self.keys
        try:
            with self._client() as client:
                document = self._json(client.get(self.discover()["jwks_uri"]))
        except httpx.HTTPError as exc:
            raise SsoRefused("sso_unavailable", type(exc).__name__) from None
        keys = document.get("keys") if isinstance(document, dict) else None
        if not isinstance(keys, list):
            raise SsoRefused("sso_unavailable", "provider key set is malformed")
        self.keys, self.keys_at = keys, time.monotonic()
        return keys

    def authorization_url(self, state, nonce, verifier, reauthenticate=False):
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        endpoint = self.discover()["authorization_endpoint"]
        params = dict(response_type="code", client_id=self.config["client_id"],
                      redirect_uri=self.config["redirect_uri"], scope=self.config["scopes"],
                      state=state, nonce=nonce, code_challenge=challenge, code_challenge_method="S256")
        if reauthenticate:
            # The person must enter their company credentials now, not ride on an open provider session.
            params.update(prompt="login", max_age=str(LINK_MAX_AGE))
        query = urlencode(params)
        return endpoint + ("&" if urlsplit(endpoint).query else "?") + query

    def _secret(self):
        if not self.config["secret_file"]:
            return None
        try:
            with open(self.config["secret_file"], encoding="utf-8") as handle:
                return handle.read().strip()
        except (OSError, UnicodeDecodeError):
            raise SsoRefused("sso_unavailable", "client secret file unreadable") from None

    def exchange(self, code, verifier, nonce):
        metadata = self.discover()
        form = dict(grant_type="authorization_code", code=code, redirect_uri=self.config["redirect_uri"],
                    code_verifier=verifier, client_id=self.config["client_id"])
        secret = self._secret()
        auth = None
        if secret is not None:
            methods = metadata.get("token_endpoint_auth_methods_supported") or ["client_secret_basic"]
            if "client_secret_basic" in methods:
                auth = httpx.BasicAuth(self.config["client_id"], secret)
            else:
                form["client_secret"] = secret
        try:
            with self._client() as client:
                response = client.post(metadata["token_endpoint"], data=form, auth=auth)
        except httpx.HTTPError as exc:
            raise SsoRefused("sso_unavailable", type(exc).__name__) from None
        if 400 <= response.status_code < 500:
            # The provider answered and refused this code (used, expired, or for another attempt or client).
            raise SsoRefused("sso_failed", f"token endpoint refused the code ({response.status_code})")
        answer = self._json(response)
        token = answer.get("id_token") if isinstance(answer, dict) else None
        if not isinstance(token, str):
            raise SsoRefused("sso_failed", "token response has no id_token")
        try:
            claims = verify_signature(token, self.signing_keys())
        except SsoRefused:
            # A rotated key: fetch the key set again once before refusing.
            claims = verify_signature(token, self.signing_keys(refresh=True))
        return check_claims(claims, self.config, nonce)


def check_reauthentication(claims, started, now=None):
    """A link needs proof that the person authenticated at the provider after linking started."""
    now = time.time() if now is None else now
    value = claims.get("auth_time")
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
        raise SsoRefused("sso_reauthentication_required", "id_token auth_time missing")
    if value < started - CLOCK_SKEW:
        raise SsoRefused("sso_reauthentication_required", "provider did not authenticate again")
    if value > now + CLOCK_SKEW:
        raise SsoRefused("sso_reauthentication_required", "auth_time in the future")
    if now - value > LINK_MAX_AGE + CLOCK_SKEW:
        raise SsoRefused("sso_reauthentication_required", "authentication older than max_age")


def identity_label(claims):
    """What people see as the linked identity: a verified e-mail, the proposed login name or the name."""
    candidates = []
    if claims.get("email_verified") is True:
        candidates.append(claims.get("email"))
    candidates += [claims.get("preferred_username"), claims.get("name")]
    for value in candidates:
        if not isinstance(value, str):
            continue
        text = " ".join("".join(ch for ch in value if not unicodedata.category(ch).startswith("C")).split())
        if text:
            return text[:LABEL_LENGTH]
    return None


# --- accounts -----------------------------------------------------------------------------------

def _digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def safe_next(value):
    """A path on this server to open after sign-in; anything a browser could read differently becomes "/"."""
    if (not isinstance(value, str) or not value.startswith("/") or value.startswith("//") or "\\" in value
            or len(value) > 512 or any(unicodedata.category(ch).startswith("C") for ch in value)):
        return "/"
    path = value.partition("#")[0].partition("?")[0]
    lowered = path.lower()
    segments = path.split("/")
    if ("" in segments[1:-1] or "." in segments or ".." in segments or segments[1].lower() == "api"
            or any(mark in lowered for mark in ("%2f", "%5c", "%2e", "%00", "%0a", "%0d", "%09"))):
        return "/"
    return value


class SingleSignOn:
    def __init__(self, accounts, config, policy, provider=None):
        self.accounts, self.config, self.policy = accounts, config, policy
        self.provider = provider or Provider(config)
        with accounts._db() as db:
            # Attempts live ten minutes; a table from before the asking session was recorded is replaced.
            if not {"session_hash", "started"} <= {row["name"] for row in db.execute("PRAGMA table_info(sso_pending)")}:
                db.execute("DROP TABLE IF EXISTS sso_pending")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS sso_pending(state_hash TEXT PRIMARY KEY, nonce TEXT NOT NULL,
                    verifier TEXT NOT NULL, browser_hash TEXT NOT NULL, link_user TEXT, next TEXT NOT NULL,
                    expires REAL NOT NULL, session_hash TEXT, started REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS sso_accounts(user_id TEXT PRIMARY KEY, origin TEXT NOT NULL,
                    approved INTEGER NOT NULL, password_login INTEGER NOT NULL, at REAL NOT NULL, label TEXT);
            """)
            # Approvals made before labels were kept stay; the label arrives with the next sign-in.
            if "label" not in {row["name"] for row in db.execute("PRAGMA table_info(sso_accounts)")}:
                db.execute("ALTER TABLE sso_accounts ADD COLUMN label TEXT")

    def start(self, next_path, link_user=None, session_token=None):
        """Begin an attempt. Linking names the account and the signed-in session that asked for it."""
        if (link_user is None) != (session_token is None):
            raise ValueError("linking needs the account and its session")
        state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        verifier, browser = secrets.token_urlsafe(48), secrets.token_urlsafe(32)
        url = self.provider.authorization_url(state, nonce, verifier, reauthenticate=link_user is not None)
        now = time.time()
        with self.accounts._db() as db:
            db.execute("DELETE FROM sso_pending WHERE expires<=?", (now,))
            if db.execute("SELECT count(*) FROM sso_pending").fetchone()[0] >= 1000:
                raise SsoRefused("sso_busy")
            db.execute("""INSERT INTO sso_pending(state_hash, nonce, verifier, browser_hash, link_user, next,
                                                    expires, session_hash, started) VALUES(?,?,?,?,?,?,?,?,?)""",
                       (_digest(state), nonce, verifier, _digest(browser), link_user, safe_next(next_path),
                        now + FLOW_SECONDS, _digest(session_token) if session_token else None, now))
        return url, browser

    def _consume(self, state, browser):
        if not isinstance(state, str) or not state or len(state) > 256:
            raise SsoRefused("sso_expired")
        with self.accounts._db() as db:
            row = db.execute("SELECT * FROM sso_pending WHERE state_hash=?", (_digest(state),)).fetchone()
            if row is not None:
                db.execute("DELETE FROM sso_pending WHERE state_hash=?", (_digest(state),))
        # The state must come back to the browser that started it (no injected sign-in).
        if (row is None or row["expires"] <= time.time() or not browser
                or not hmac.compare_digest(row["browser_hash"], _digest(browser))):
            raise SsoRefused("sso_expired")
        return dict(row)

    def pending_next(self, state, browser):
        """Where to return when the provider reports an error, consuming the attempt."""
        try:
            return self._consume(state, browser)
        except SsoRefused:
            return None

    def _username(self, claims):
        claim = self.config["username_claim"]
        proposed = claims.get(claim)
        # An address the provider has not verified is not shown to the administrator as a login name.
        if claim == "email" and claims.get("email_verified") is not True:
            proposed = None
        if isinstance(proposed, str) and re.fullmatch(r"[A-Za-z0-9_.@-]{3,80}", proposed):
            return proposed
        return "sso-" + _digest(self.config["issuer"] + "\0" + claims["sub"])[:12]

    def _display_name(self, claims, username):
        from backend.engine.shared_accounts import AccountError, validate_display_name
        for name in (claims.get("name"), " ".join(filter(None, (claims.get("family_name"), claims.get("given_name"))))):
            try:
                return validate_display_name(name)
            except AccountError:
                continue
        return username

    def finish(self, state, browser, code):
        pending = self._consume(state, browser)
        try:
            return self._finish(pending, code)
        except SsoRefused as exc:
            exc.next = pending["next"]
            raise

    def _finish(self, pending, code):
        if not isinstance(code, str) or not code or len(code) > 4096:
            raise SsoRefused("sso_failed", "authorization code missing")
        claims = self.provider.exchange(code, pending["verifier"], pending["nonce"])
        subject, issuer = claims["sub"], self.config["issuer"]
        label = identity_label(claims)
        requested = None
        with self.accounts._db() as db:
            row = db.execute("""SELECT users.* FROM external_identities JOIN users ON users.id=external_identities.user_id
                                WHERE provider=? AND issuer=? AND subject=?""", (PROVIDER, issuer, subject)).fetchone()
            link_user = pending["link_user"]
            if link_user:
                # Only the session that asked, still signed in, may attach an identity to its account.
                asked = db.execute("""SELECT 1 FROM sessions JOIN users ON users.id=sessions.user_id
                                      WHERE token_hash=? AND user_id=? AND expires>? AND disabled=0""",
                                   (pending["session_hash"] or "", link_user, self.accounts.now())).fetchone()
                if asked is None:
                    self.accounts._audit(db, link_user, "identity.link", None, "denied",
                                         reason="session_unavailable", provider=PROVIDER)
                    db.commit()
                    raise SsoRefused("sso_expired")
                try:
                    check_reauthentication(claims, pending["started"])
                except SsoRefused as refused:
                    self.accounts._audit(db, link_user, "identity.link", None, "denied",
                                         reason="reauthentication_missing", provider=PROVIDER)
                    db.commit()
                    raise refused
                if row is not None and row["id"] != link_user:
                    raise SsoRefused("sso_linked_elsewhere")
                if row is None:
                    row = db.execute("SELECT * FROM users WHERE id=? AND disabled=0", (link_user,)).fetchone()
                    if row is None:
                        raise SsoRefused("sso_failed", "linking account unavailable")
                    if db.execute("SELECT 1 FROM external_identities WHERE provider=? AND user_id=?",
                                  (PROVIDER, link_user)).fetchone():
                        raise SsoRefused("sso_already_linked")
                    db.execute("INSERT INTO external_identities VALUES(?,?,?,?)", (PROVIDER, issuer, subject, link_user))
                    db.execute("""INSERT INTO sso_accounts(user_id, origin, approved, password_login, at, label)
                                  VALUES(?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET label=excluded.label""",
                               (link_user, "linked", 1, 1, time.time(), label))
                    self.accounts._audit(db, link_user, "identity.link", None, "allowed", provider=PROVIDER,
                                         user_id=link_user)
            elif row is None and self.config["new_accounts"] == "approve":
                # A request needs someone to approve it; sign-in never creates the installation's first account.
                if not db.execute("SELECT 1 FROM users WHERE administrator=1 AND disabled=0").fetchone():
                    raise SsoRefused("sso_not_linked")
                username = self._username(claims)
                # Names that differ only by letter case would read as the same person in the user list.
                if db.execute("SELECT 1 FROM users WHERE lower(username)=lower(?)", (username,)).fetchone():
                    raise SsoRefused("sso_username_taken")
                # The password is random and never shown: the account signs in only through the provider
                # until an administrator sets a temporary password.
                created = self.accounts._create(db, username, secrets.token_urlsafe(32), False,
                                                self._display_name(claims, username))
                db.execute("UPDATE users SET disabled=1 WHERE id=?", (created["id"],))
                db.execute("INSERT INTO external_identities VALUES(?,?,?,?)", (PROVIDER, issuer, subject, created["id"]))
                db.execute("""INSERT INTO sso_accounts(user_id, origin, approved, password_login, at, label)
                              VALUES(?,?,?,?,?,?)""", (created["id"], "requested", 0, 0, time.time(), label))
                self.accounts._audit(db, created["id"], "identity.request", None, "allowed", provider=PROVIDER,
                                     user_id=created["id"])
                requested = created["id"]
            elif row is None:
                self.accounts._audit(db, "unknown", "session.sso", None, "denied", reason="identity_not_linked",
                                     provider=PROVIDER)
                db.commit()
                raise SsoRefused("sso_not_linked")
            if requested is None:
                # An interrupted earlier approval or enabling password use with the provider off
                # may leave the account enabled while its company sign-in still awaits approval.
                approved = db.execute("SELECT approved FROM sso_accounts WHERE user_id=?", (row["id"],)).fetchone()
                if approved and not approved[0]:
                    if link_user:
                        # Keep an explicitly re-linked request available for administrator review.
                        # No provider session is issued and the local session stays in place.
                        db.commit()
                    raise SsoRefused("sso_pending_approval")
                if row["disabled"]:
                    raise SsoRefused("sso_disabled")
                db.execute("DELETE FROM sessions WHERE expires<=?", (self.accounts.now() - 86400,))
                if link_user:  # the new session replaces the one that asked
                    db.execute("DELETE FROM sessions WHERE token_hash=?", (pending["session_hash"],))
                # The provider may have changed what it calls this person (a new e-mail address).
                db.execute("""INSERT INTO sso_accounts(user_id, origin, approved, password_login, at, label)
                              VALUES(?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET label=excluded.label""",
                           (row["id"], "linked", 1, 1, time.time(), label))
                session = self.accounts._session(db, row, self.policy.idle_seconds, "cookie",
                                                 self.policy.absolute_seconds)
                self.accounts._audit(db, row["id"], "session.sso", None, "allowed", provider=PROVIDER,
                                     linked=bool(link_user))
                return session, pending["next"], bool(link_user)
        raise SsoRefused("sso_pending_approval")

    def details(self, user_ids=None):
        with self.accounts._db() as db:
            linked = {r[0] for r in db.execute("SELECT user_id FROM external_identities WHERE provider=?", (PROVIDER,))}
            rows = {r["user_id"]: r for r in db.execute("SELECT * FROM sso_accounts")}
        def one(uid):
            row = rows.get(uid)
            return dict(sso_linked=uid in linked, sso_pending=bool(uid in linked and row and not row["approved"]),
                        password_login=bool(row is None or row["password_login"]),
                        sso_identity=row["label"] if row is not None and uid in linked else None)
        return {uid: one(uid) for uid in (user_ids if user_ids is not None else linked | rows.keys())}

    def unlink(self, user_id, actor, session_token, *, own=False):
        with self.accounts._db() as db:
            if own:
                self.accounts._require_session(db, actor, session_token, "identity.unlink", None)
                row = db.execute("SELECT password_login FROM sso_accounts WHERE user_id=?", (user_id,)).fetchone()
                if row is not None and not row[0]:
                    raise SsoRefused("password_required")
            else:
                self.accounts._require_admin(db, actor, "identity.unlink", session_token)
            if not db.execute("DELETE FROM external_identities WHERE provider=? AND user_id=?",
                              (PROVIDER, user_id)).rowcount:
                raise SsoRefused("sso_not_linked")
            db.execute("UPDATE sso_accounts SET label=NULL WHERE user_id=?", (user_id,))
            self.accounts._audit(db, actor, "identity.unlink", None, "allowed", provider=PROVIDER, user_id=user_id)


# --- routes -------------------------------------------------------------------------------------

class LinkStart(BaseModel):
    model_config = ConfigDict(extra="forbid")
    next: str = Field(default="/", max_length=512)
    password: str = Field(max_length=1024)


def _with_query(path, key, value):
    base, mark, fragment = path.partition("#")
    return base + ("&" if "?" in base else "?") + urlencode({key: value}) + mark + fragment


def refused(code, next_path="/"):
    response = RedirectResponse(_with_query(safe_next(next_path), "sso_error", code), 303)
    response.delete_cookie(FLOW_COOKIE, path=FLOW_PATH, secure=True, httponly=True, samesite="lax")
    return response


def busy(next_path):
    """Too many attempts from one address in a minute: back to the page with the reason, no pending row."""
    return RedirectResponse(_with_query(safe_next(next_path), "sso_error", "sso_busy"), 303)


def install(app, accounts, policy, origins, set_session_cookies, environ=None, provider=None):
    """Register the sign-in routes on the team application. Returns the SingleSignOn or None.

    The provider knows one return address, at the first of the server's addresses (``origins``). An attempt that
    begins at another of them is sent there first: its cookie would not travel to the return address."""
    origin = origins[0]
    elsewhere = {address.removeprefix("https://") for address in origins[1:]}

    def main_address_only(request):
        return request.headers.get("host", "").lower() in elsewhere

    try:
        config = from_environment(origin, environ)
    except SsoConfigError as exc:
        raise SystemExit(str(exc)) from exc
    sso = SingleSignOn(accounts, config, policy, provider) if config else None
    app.state.sso = sso

    # Earlier versions could issue sessions between account activation and approval.
    # Old sessions do not record how the person signed in. End only pending applicants'
    # sessions once, including on an upgrade while the provider is turned off.
    with accounts._db() as db:
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='sso_accounts'").fetchone():
            first = db.execute("INSERT OR IGNORE INTO account_meta VALUES('sso_approval_sessions','1')")
            if first.rowcount:
                db.execute("""DELETE FROM sessions WHERE user_id IN
                              (SELECT user_id FROM sso_accounts WHERE origin='requested' AND approved=0)""")

    def flow_cookie(response, value):
        response.set_cookie(FLOW_COOKIE, value, httponly=True, secure=True, samesite="lax",
                            max_age=FLOW_SECONDS, path=FLOW_PATH)
        return response

    @app.get("/api/session/sign-in-options")
    def sign_in_options():
        return {"sso": {"name": config["name"]} if sso else None}

    @app.get("/api/session/sso/start")
    def start(request: Request, next: str = "/"):
        if sso is None:
            return JSONResponse(dict(code="sso_unconfigured", message="사내 계정 로그인이 설정되지 않았습니다."), 404)
        if main_address_only(request):
            return RedirectResponse(origin + FLOW_PATH + "/start?" + urlencode({"next": safe_next(next)}), 303)
        try:
            url, browser = sso.start(next)
        except SsoRefused as exc:
            log.warning("Single sign-on could not start: %s %s", exc.code, exc.detail)
            return refused(exc.code, next)
        return flow_cookie(RedirectResponse(url, 303), browser)

    @app.post("/api/session/sso/link")
    def link(body: LinkStart, request: Request):
        if sso is None:
            return JSONResponse(dict(code="sso_unconfigured", message="사내 계정 로그인이 설정되지 않았습니다."), 404)
        if main_address_only(request):
            return JSONResponse(dict(code="sso_main_address", message="사내 계정은 " + origin
                                     + " 주소로 로그인한 뒤 연결하십시오.", details={"address": origin}), 409)
        actor = request.state.account_user
        # A second way into the account is added only by the person who knows its password: a session
        # left open or taken over cannot attach another identity. Wrong answers count towards the lockout.
        from backend.team_server import client_address, device_marker

        accounts.verify_password(actor["id"], body.password, client_address(request),
                                 device_marker(request, actor["username"]))
        try:
            url, browser = sso.start(body.next, link_user=actor["id"],
                                     session_token=request.state.account_session_token)
        except SsoRefused as exc:
            return JSONResponse(dict(code=exc.code, message="사내 계정 연결을 시작하지 못했습니다."), 502)
        return flow_cookie(JSONResponse({"authorization_url": url}), browser)

    @app.get("/api/session/sso/callback")
    def callback(request: Request, state: str = "", code: str = "", error: str = ""):
        if sso is None:
            return refused("sso_unconfigured")
        browser = request.cookies.get(FLOW_COOKIE, "")
        if error:
            pending = sso.pending_next(state, browser)
            return refused("sso_cancelled" if error == "access_denied" else "sso_failed",
                           pending["next"] if pending else "/")
        try:
            session, next_path, linked = sso.finish(state, browser, code)
        except SsoRefused as exc:
            log.warning("Single sign-on refused: %s %s", exc.code, exc.detail)
            return refused(exc.code, exc.next)
        target = _with_query(next_path, "sso", "linked") if linked else next_path
        response = set_session_cookies(RedirectResponse(target, 303), session, policy)
        response.delete_cookie(FLOW_COOKIE, path=FLOW_PATH, secure=True, httponly=True, samesite="lax")
        return response

    @app.delete("/api/session/sso/link")
    def unlink_own(request: Request):
        if sso is None:
            return JSONResponse(dict(code="sso_unconfigured", message="사내 계정 로그인이 설정되지 않았습니다."), 404)
        actor = request.state.account_user
        try:
            sso.unlink(actor["id"], actor["id"], request.state.account_session_token, own=True)
        except SsoRefused as exc:
            message = ("비밀번호가 없는 계정은 사내 계정 연결을 끊을 수 없습니다. 관리자에게 임시 비밀번호를 요청하십시오."
                       if exc.code == "password_required" else "연결된 사내 계정이 없습니다.")
            return JSONResponse(dict(code=exc.code, message=message), 409)
        return {"unlinked": True}

    @app.delete("/api/session/users/{identifier}/sso")
    def unlink_user(identifier: str, request: Request):
        if sso is None:
            return JSONResponse(dict(code="sso_unconfigured", message="사내 계정 로그인이 설정되지 않았습니다."), 404)
        actor = request.state.account_user
        try:
            sso.unlink(identifier, actor["id"], request.state.account_session_token)
        except SsoRefused:
            return JSONResponse(dict(code="sso_not_linked", message="연결된 사내 계정이 없습니다."), 409)
        return {"unlinked": True, "user_id": identifier}

    return sso
