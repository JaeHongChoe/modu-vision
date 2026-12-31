"""Correlate a failed simulated PLC exchange across two processes on the same monotonic clock."""
import os
from pathlib import Path
import struct
import time
import weakref


def watch_registers():
    """Called in the test gateway only. Observe the device the real transport installs."""
    if not (path := os.getenv("MODU_TEST_MODBUS_TRACE")):
        return
    from protocols import LocalModbus
    original = LocalModbus.__init__
    try:
        log = open(path, "a", buffering=1, encoding="ascii")
    except OSError as error:
        print(f"register trace unavailable: {error}")
        return

    def watched(link):
        original(link)
        store = link.device.setValues

        def write(function, address, values):
            result = store(function, address, values)
            if function == 16:  # Write Multiple Registers from the PLC
                seq, beat, _, _, phase = link.device.getValues(3, 0, 5)
                try:
                    log.write(f"{time.monotonic_ns()} register {seq} {beat} {phase}\n")
                except OSError as error:
                    print(f"register trace incomplete: {error}")
            return result

        link.device.setValues = write

    LocalModbus.__init__ = watched


class Exchanges:
    def __init__(self, folder):
        self.path = Path(folder) / "modbus.trace"
        self.events = []
        self.command = (0, 0, 0)
        self.streams = weakref.WeakKeyDictionary()
        self.connections = 0

    def connected(self, client, server):
        self.connections += 1
        self.streams[client] = self.streams[server] = self.connections

    def record(self, event, command=None):
        if command is not None:
            self.command = command
        self.events.append((time.monotonic_ns(), event, *self.command))

    def forward(self, direction, writer, data):
        # Preserve the actual bytes per forward. Decode the stream only if an assertion fails.
        self.events.append((time.monotonic_ns(), direction, *self.command, self.streams[writer], data))

    def story(self, entries):
        rows = []
        pending, requests = {}, {}
        for when, event, seq, beat, phase, *data in self.events:
            if not data:
                rows.append((when, event, seq, beat, phase))
                continue
            # TCP can split or coalesce frames. A partial frame gets the PLC context
            # at forwarding time. Complete write requests get the words on the wire.
            stream, chunk = data
            buffer = pending.setdefault((event, stream), bytearray())
            buffer.extend(chunk)
            complete = False
            while len(buffer) >= 7:
                tx, _, size = struct.unpack_from(">HHH", buffer)
                if size < 2 or size > 254:
                    rows.append((when, f"proxy-{event}/bad-length={size}", seq, beat, phase))
                    buffer.clear()
                    complete = True
                    break
                if len(buffer) < size + 6:
                    break
                frame = buffer[:size + 6]
                del buffer[:size + 6]
                complete = True
                code = frame[7]
                if event == "up" and code == 16 and len(frame) >= 23:
                    seq, beat, _, _, phase = struct.unpack_from(">5H", frame, 13)
                if event == "up":
                    requests[stream, tx] = seq, beat, phase
                else:
                    seq, beat, phase = requests.get((stream, tx), (seq, beat, phase))
                rows.append((when, f"proxy-{event}/conn={stream}/tx={tx}/fc={code}", seq, beat, phase))
            if not complete or buffer:
                rows.append((when, f"proxy-{event}/partial={len(buffer)}", seq, beat, phase))
        try:
            updates = self.path.read_text(encoding="ascii").splitlines(keepends=True)
        except OSError as error:
            updates = []
            rows.append((time.monotonic_ns(), f"register-trace-unavailable/{type(error).__name__}", *self.command))
        for line in updates:
            fields = line.split()
            if line.endswith("\n") and len(fields) == 5:
                rows.append((int(fields[0]), fields[1], *map(int, fields[2:])))
        # Do not bury the part named in the assertion under traffic for earlier parts.
        spans = [entry["trace"] for entry in entries if "trace" in entry]
        return ["monotonic_ns event seq beat phase", *(
            f"{when} {event} {seq} {beat} {phase}"
            for when, event, seq, beat, phase in sorted(rows)
            if not spans or any(start <= when <= end for start, end in spans))]
