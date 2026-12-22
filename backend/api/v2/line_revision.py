"""The decision number of a line record, as an account that must not learn a hidden first verdict gets it.

A line record waits for a second person only after a pass: a reject takes effect at once. A record that waits in the
re-check list with one decision therefore tells that the first person passed it. An account the first verdict is
hidden from (``request.state.blind_reader``) gets, for every line record alike, a number that changes with each
decision and does not count them. It sends that number back with its own decision. While nobody's decision stands for
that account (``open_to``), only that number is taken from it: a plain count would let it find out by trial how many
decisions there are.

The key lives as long as the server process. After a restart an open screen is refused once as out of date and reads
the record again.
"""
import hmac
import secrets

_KEY = secrets.token_bytes(32)
_MARK = 1 << 48  # a token is never mistaken for a count, and stays an exact number in a browser


def token(decision_id, count):
    return _MARK | int.from_bytes(hmac.digest(_KEY, f"{decision_id}/{count}".encode(), "sha256")[:6], "big")


def open_to(item, user):
    """Whether the record looks undecided to ``user``: no decision stands, or another person's pass waits."""
    return item.get("humanVerdict") is None and (item.get("lineSecondCheck") or {}).get("first") != user


def shown(blind, decision_id, count):
    return token(decision_id, count) if blind else count


def matches(blind, decision_id, given, count):
    return given == token(decision_id, count) or (not blind and given == count)
