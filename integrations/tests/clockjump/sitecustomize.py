"""Test-only wall-clock jump for a gateway process (never installed with the product).

The offset in seconds is read from MODU_TEST_CLOCK_FILE. time.time and time.time_ns move;
the monotonic clock does not, exactly as when an operator or NTP steps the system clock.
"""
import os
import time

_file = os.environ.get("MODU_TEST_CLOCK_FILE")
if _file:
    _real_time, _real_ns, _state = time.time, time.time_ns, [0.0, -1.0]

    def _offset():
        now = time.monotonic()
        if now - _state[1] > .02:
            _state[1] = now
            try:
                with open(_file, encoding="utf-8") as handle:
                    _state[0] = float(handle.read().strip() or 0)
            except (OSError, ValueError):
                pass
        return _state[0]

    time.time = lambda: _real_time() + _offset()
    time.time_ns = lambda: _real_ns() + int(_offset() * 1e9)
