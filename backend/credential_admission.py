"""Bound expensive credential checks per listener, including simultaneous requests."""
from datetime import datetime, timezone
import ipaddress
import json
import logging
import os
from pathlib import Path
import time
from threading import Lock

log = logging.getLogger(__name__)

# With --behind-proxy, a request that arrives without X-Forwarded-For cannot be told apart from any other such
# request: they all share this one address (security review RV-3). The operation status and the installation check
# warn while this happens.
NO_CLIENT_ADDRESS = "proxy-without-client-address"
PROXY_WARNING = Path("state") / "proxy-client-address-missing.json"
PROXY_WARNING_HOURS = 24


def address_bucket(host):
    """The address a request is counted against: an IPv6 address by its /64 network, everything else as it is.

    One machine owns a whole IPv6 /64 and can change addresses inside it at will (security review RV-1)."""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return host or ""
    if address.version == 6:
        if address.ipv4_mapped:
            return str(address.ipv4_mapped)
        return str(ipaddress.ip_network(f"{address}/64", strict=False))
    return str(address)


def client_address(request, behind_proxy=False, data=None):
    """The address a sign-in attempt is counted against (the forwarded client address with --behind-proxy)."""
    if behind_proxy and "x-forwarded-for" not in request.headers:
        proxy_address_missing(data)
        return NO_CLIENT_ADDRESS
    return address_bucket(request.client.host if request.client else "")


_proxy_notice = {}  # data folder -> when the record was last written


def proxy_address_missing(data, now=None):
    """Log once per data folder and process, and record (at most once a minute) that the proxy sent no client
    address."""
    now = time.time() if now is None else now
    key = str(data)
    if key not in _proxy_notice:
        _proxy_notice[key] = 0.0
        log.warning("Reverse proxy sent a request without X-Forwarded-For: every such request shares one address "
                    "for sign-in limits. Add 'proxy_set_header X-Forwarded-For $remote_addr;' to the proxy.")
    if data is None or now - _proxy_notice[key] < 60:
        return
    _proxy_notice[key] = now
    path = Path(data) / PROXY_WARNING
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_suffix(".tmp")
        seen = datetime.fromtimestamp(now, timezone.utc).isoformat()
        temporary.write_text(json.dumps({"lastSeen": seen}), encoding="utf-8")
        os.replace(temporary, path)
    except OSError:
        pass


def proxy_warning(data, now=None):
    """When the proxy last sent a request without a client address, if within the last day; otherwise None."""
    try:
        seen = datetime.fromisoformat(json.loads((Path(data) / PROXY_WARNING).read_text(encoding="utf-8"))["lastSeen"])
    except (OSError, ValueError, KeyError, TypeError):
        return None
    now = time.time() if now is None else now
    if seen.tzinfo is None or now - seen.timestamp() > PROXY_WARNING_HOURS * 3600:
        return None
    return seen


class FailureWindow:
    """Per-address and listener-wide limits for one minute.

    ``reserve`` attempts per address are admitted even when the listener-wide total is used up: otherwise
    total // per_peer addresses could refuse every other address for the rest of the minute. That reserve has a
    listener-wide ceiling of its own (``reserve_total``, the total by default), so many addresses together never
    get more than total + reserve_total expensive checks a minute (security review RV-2). IPv6 addresses count
    by their /64 network."""

    def __init__(self, per_peer, total, reserve=0, reserve_total=None):
        self.per_peer = per_peer
        self.total = total
        self.kept_per_peer = reserve
        self.reserve_total = total if reserve_total is None else reserve_total
        self.window = None
        self.counts = {}
        self.used = 0
        self.lock = Lock()

    def reserve(self, peer, now):
        peer = address_bucket(peer)
        with self.lock:
            window = int(now // 60) + 1
            if window != self.window:
                self.window = window
                self.counts.clear()
                self.used = 0
            count = self.counts.get(peer, 0)
            if count >= self.per_peer:
                return None
            if self.used >= self.total and (count >= self.kept_per_peer
                                            or self.used >= self.total + self.reserve_total):
                return None
            self.counts[peer] = count + 1
            self.used += 1
            return window

    def success(self, peer, ticket):
        peer = address_bucket(peer)
        with self.lock:
            if ticket != self.window or peer not in self.counts:
                return
            self.used -= 1
            self.counts[peer] -= 1
            if not self.counts[peer]:
                del self.counts[peer]
