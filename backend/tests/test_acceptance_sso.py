"""Acceptance review: a sign-in answer belongs to the browser that started that sign-in.

The attacker starts a company sign-in, completes it at the provider and hands the victim the callback link while
the victim's browser has its own sign-in attempt open (so it holds a flow cookie of its own). The callback must
be refused and the victim must not be signed in as the attacker's identity.
"""
from urllib.parse import parse_qs, urlsplit

import httpx

from backend.tests.test_team_server import login
from backend.tests.test_team_sso import browser, idp, link, team  # noqa: F401


def test_a_callback_from_another_browsers_attempt_is_refused_while_this_browser_has_its_own(team, idp):
    app, client = team
    link(client, login(client, "member"), idp, "kim")
    attacker, victim = browser(app), browser(app)
    started = attacker.get("/api/session/sso/start", follow_redirects=False)
    query = {k: v[0] for k, v in parse_qs(urlsplit(started.headers["location"]).query).items()}
    answer = httpx.get(idp.issuer + "/approve", params=dict(query, user="kim"), verify=str(idp.cert),
                       follow_redirects=False)
    callback = urlsplit(answer.headers["location"])
    assert victim.get("/api/session/sso/start", follow_redirects=False).status_code == 303
    landed = victim.get(callback.path + "?" + callback.query, follow_redirects=False)
    assert landed.headers["location"] == "/?sso_error=sso_expired"
    assert victim.get("/api/session/me").status_code == 401
