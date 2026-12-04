"""Bound expensive credential checks per listener, including simultaneous requests."""
from threading import Lock


class FailureWindow:
    def __init__(self, per_peer, total):
        self.per_peer = per_peer
        self.total = total
        self.window = None
        self.counts = {}
        self.used = 0
        self.lock = Lock()

    def reserve(self, peer, now):
        with self.lock:
            window = int(now // 60) + 1
            if window != self.window:
                self.window = window
                self.counts.clear()
                self.used = 0
            count = self.counts.get(peer, 0)
            if count >= self.per_peer or self.used >= self.total:
                return None
            self.counts[peer] = count + 1
            self.used += 1
            return window

    def success(self, peer, ticket):
        with self.lock:
            if ticket != self.window:
                return
            self.used -= 1
            self.counts[peer] -= 1
            if not self.counts[peer]:
                del self.counts[peer]
