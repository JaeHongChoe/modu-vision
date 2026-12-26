"""Experiments for docs/rebuild/design-capture-evidence-2026-12-22.md. Not part of the product or its tests.

Runs Aravis's fake GigE camera with three things it lacks: a trigger line, a line-edge counter
and a timestamp latch. A UDP relay between camera and host delays, drops or re-stamps chosen
frames, so the whole path from camera register to Harvesters is the real one. Every image carries
the host time of its exposure in its first bytes; that is the ground truth no judge may read.

Seven judges see the same frames. Four use what today's path gives:
  current   the hardware rule of integrations/collector/collector.py at f7204f305
  order     "one trigger, one frame, consecutive frame ids since a clean start"
  bare      T0 < device timestamp <= T1 and nothing else
  latch     the first proposal, refuted in crosscheck-capture-evidence-2026-12-22.md: bare, one
            edge in between, an even camera clock

Three use an IDEALISED camera no product is known to be: it returns, inside the image, a 64-bit
value that names the trigger occurrence. The host writes a new value for every part and each judge
wants exactly one exposure, and one photo with this part's value. They differ in where it is fixed:
  start     the register's value when the exposure starts (what a FrameStart chunk could give)
  accept    the register's value when the camera accepts the trigger
  carried   the value is part of the trigger itself. The study also uses it to tell whose trigger
            fired, so this judge is right by construction: it shows what the contract buys, not
            that a camera keeps it

WRONG is a photo exposed outside the part's window. `foreign` counts passes exposed inside the
window by a trigger that was not the part's own.

Usage (inside `unshare -rn`, so that the loopback camera port is private):
  python capture_evidence_study.py LIBARAVIS PRODUCER.cti FAKE_CAMERA.xml [scenario ...]
"""
from __future__ import annotations

import ctypes
import heapq
import json
import os
from pathlib import Path
import socket
import statistics
import struct
import subprocess
import sys
import tempfile
import threading
import time

ROOT = Path(__file__).resolve().parents[2]
SERIAL = "EVIDENCE1"
# Free addresses in the fake camera's register file.
EDGES, EXPOSURES = 0x8000, 0x8004
LATCH, LATCHED, STREAM_PORT, TRIGGER = 0x944, 0x948, 0xD00, 0x30C
MARK = 0x8010
FEATURES = """
	<Command Name="TimestampLatch" NameSpace="Standard"><pValue>TimestampLatchReg</pValue><CommandValue>2</CommandValue></Command>
	<IntReg Name="TimestampLatchReg" NameSpace="Custom"><Address>0x944</Address><Length>4</Length><AccessMode>RW</AccessMode><pPort>Device</pPort><Cachable>NoCache</Cachable><Sign>Unsigned</Sign><Endianess>BigEndian</Endianess></IntReg>
	<IntReg Name="TimestampLatchValue" NameSpace="Standard"><Address>0x948</Address><Length>8</Length><AccessMode>RO</AccessMode><pPort>Device</pPort><Cachable>NoCache</Cachable><Sign>Unsigned</Sign><Endianess>BigEndian</Endianess></IntReg>
	<IntReg Name="LineEdgeCount" NameSpace="Custom"><Address>0x8000</Address><Length>4</Length><AccessMode>RO</AccessMode><pPort>Device</pPort><Cachable>NoCache</Cachable><Sign>Unsigned</Sign><Endianess>BigEndian</Endianess></IntReg>
	<IntReg Name="ExposureCount" NameSpace="Custom"><Address>0x8004</Address><Length>4</Length><AccessMode>RO</AccessMode><pPort>Device</pPort><Cachable>NoCache</Cachable><Sign>Unsigned</Sign><Endianess>BigEndian</Endianess></IntReg>
	<IntReg Name="OccurrenceMark" NameSpace="Custom"><Address>0x8010</Address><Length>8</Length><AccessMode>RW</AccessMode><pPort>Device</pPort><Cachable>NoCache</Cachable><Sign>Unsigned</Sign><Endianess>BigEndian</Endianess></IntReg>
</RegisterDescription>"""


def extended(xml, software):
    """The fake camera only answers trigger source value 1; give that value to the input line."""
    old = xml
    xml = xml if software else xml.replace('<EnumEntry Name="Line0" NameSpace="Standard">\n\t\t\t<Value>0</Value>',
                      '<EnumEntry Name="Line0" NameSpace="Standard">\n\t\t\t<Value>1</Value>')
    xml = xml if software else xml.replace('<EnumEntry Name="Software" NameSpace="Standard">\n\t\t\t<Value>1</Value>',
                      '<EnumEntry Name="Software" NameSpace="Standard">\n\t\t\t<Value>0</Value>')
    assert software or xml != old
    return xml.replace("</RegisterDescription>", FEATURES).replace(
        "<pFeature>TriggerSoftware</pFeature>",
        "<pFeature>TriggerSoftware</pFeature>\n\t\t<pFeature>TimestampLatch</pFeature>\n"
        "\t\t<pFeature>TimestampLatchValue</pFeature>\n\t\t<pFeature>LineEdgeCount</pFeature>\n"
        "\t\t<pFeature>ExposureCount</pFeature>\n\t\t<pFeature>OccurrenceMark</pFeature>")


# ------------------------------------------------------------------------------ camera process

def camera_process(library, xml):
    lib = ctypes.CDLL(library)
    pointer, text = ctypes.c_void_p, ctypes.c_char_p
    lib.arv_gv_fake_camera_new_full.restype = pointer
    lib.arv_gv_fake_camera_new_full.argtypes = [text, text, text]
    lib.arv_gv_fake_camera_get_fake_camera.restype = pointer
    lib.arv_gv_fake_camera_get_fake_camera.argtypes = [pointer]
    lib.arv_fake_camera_read_register.argtypes = [pointer, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32)]
    lib.arv_fake_camera_write_register.argtypes = [pointer, ctypes.c_uint32, ctypes.c_uint32]
    lib.arv_fake_camera_write_memory.argtypes = [pointer, ctypes.c_uint32, ctypes.c_uint32, pointer]
    lib.arv_fake_camera_read_memory.argtypes = [pointer, ctypes.c_uint32, ctypes.c_uint32, pointer]
    lib.arv_fake_camera_set_trigger_frequency.argtypes = [pointer, ctypes.c_double]
    lib.arv_buffer_get_data.restype = pointer
    lib.arv_buffer_get_data.argtypes = [pointer, ctypes.POINTER(ctypes.c_size_t)]
    lib.arv_buffer_get_frame_id.restype = ctypes.c_uint64
    lib.arv_buffer_get_frame_id.argtypes = [pointer]
    device = lib.arv_gv_fake_camera_new_full(b"127.0.0.1", SERIAL.encode(), xml.encode())
    camera = lib.arv_gv_fake_camera_get_fake_camera(device)
    lib.arv_fake_camera_set_trigger_frequency(camera, 500.0)

    def read(address):
        value = ctypes.c_uint32()
        lib.arv_fake_camera_read_register(camera, address, ctypes.byref(value))
        return value.value

    def write(address, value):
        lib.arv_fake_camera_write_register(camera, address, value)

    def mark():
        value = ctypes.create_string_buffer(8)
        lib.arv_fake_camera_read_memory(camera, MARK, 8, ctypes.cast(value, pointer))
        return int.from_bytes(value.raw, "big")

    state = {"delay": 0.0, "start_delay": 0.0, "epoch": 0, "stamp": "exposure", "stuck_latch": False,
             "edges": 0, "exposures": 0}
    faults, plan, exposed_at, lock = {}, [], {}, threading.Lock()

    fill_type = ctypes.CFUNCTYPE(None, pointer, pointer, ctypes.c_uint32, ctypes.c_uint32, ctypes.c_uint32)

    def fill(buffer, _data, _exposure, _gain, _format):
        now = time.monotonic_ns()
        size = ctypes.c_size_t()
        data = lib.arv_buffer_get_data(buffer, ctypes.byref(size))
        number = lib.arv_buffer_get_frame_id(buffer)
        with lock:
            fault, accepted, carried = plan.pop(0) if plan else (None, 0, 0)
            started = mark()
            # A command from the host is accepted and exposed in one step here.
            ctypes.memmove(data, struct.pack("<QQQQQ", now, number, started,
                                             started if accepted is None else accepted, carried), 40)
            state["exposures"] += 1
            exposed_at[number] = max(0, now - state["epoch"])   # camera clock at exposure
            faults[number] = fault
        write(EXPOSURES, state["exposures"])

    callback = fill_type(fill)
    lib.arv_fake_camera_set_fill_pattern.argtypes = [pointer, fill_type, pointer, pointer]
    lib.arv_fake_camera_set_fill_pattern(camera, callback, None, None)

    relay = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    relay.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8 << 20)
    relay.bind(("127.0.0.1", 0))
    port = relay.getsockname()[1]
    target = {"port": 0}

    def registers():
        while True:
            if read(LATCH):
                if not state["stuck_latch"]:
                    value = struct.pack(">Q", max(0, time.monotonic_ns() - state["epoch"]))
                    lib.arv_fake_camera_write_memory(camera, LATCHED, 8, ctypes.cast(ctypes.c_char_p(value), pointer))
                write(LATCH, 0)
            wanted = read(STREAM_PORT) & 0xFFFF
            if wanted and wanted != port:
                target["port"] = wanted
                write(STREAM_PORT, port)
            time.sleep(.0002)

    waiting, held, wake, order = [], [], threading.Condition(), iter(range(1 << 62))

    def receive():
        while True:
            packet = bytearray(relay.recv(65536))
            number, = struct.unpack_from(">H", packet, 2)
            with lock:
                fault = faults.get(number)
            if fault == "drop" or (fault == "partial" and packet[4] & 0x0F == 3 and packet[7] == 7):
                continue
            with wake:
                if fault == "hold":
                    held.append(packet)     # until the host sends `release`
                    continue
                heapq.heappush(waiting, (time.monotonic() + state["delay"], next(order), packet))
                wake.notify()

    def send():
        while True:
            with wake:
                while not waiting or waiting[0][0] > time.monotonic():
                    wake.wait(max(0, waiting[0][0] - time.monotonic()) if waiting else None)
                _, _, packet = heapq.heappop(waiting)
            if packet[4] & 0x0F == 1:   # leader: write the camera clock's value into it
                number, = struct.unpack_from(">H", packet, 2)
                struct.pack_into(">Q", packet, 12, exposed_at[number] if state["stamp"] == "exposure"
                                 else max(0, time.monotonic_ns() - state["epoch"]))
            # A frame kept inside the camera goes to whatever stream is open when it is sent.
            relay.sendto(packet, ("127.0.0.1", target["port"]))

    for job in (registers, receive, send):
        threading.Thread(target=job, daemon=True).start()

    def edge(at, fault, fires, carried):
        time.sleep(max(0, at - time.monotonic()))
        state["edges"] += 1
        write(EDGES, state["edges"])
        if fires:
            accepted = mark()
            time.sleep(state["start_delay"])    # accepted now, exposed later
            with lock:
                if not read(TRIGGER):   # a trigger is ignored while the previous one still waits
                    plan.append((fault, accepted, carried))
                    write(TRIGGER, 1)

    print("ready", flush=True)
    for line in sys.stdin:
        order_in = json.loads(line)
        carried = order_in.pop("carried", 0)
        for at, fault, fires in order_in.pop("edges", ()):
            threading.Thread(target=edge, args=(at, fault, fires, carried), daemon=True).start()
        with lock:
            plan.extend((fault, None, carried) for fault in order_in.pop("plan", ()))
        if order_in.pop("release", False):
            with wake:
                for packet in held:
                    heapq.heappush(waiting, (time.monotonic(), next(order), packet))
                held.clear()
                wake.notify()
        if order_in.pop("reboot", False):
            state["epoch"] = time.monotonic_ns()
            lib.arv_fake_camera_write_memory(camera, MARK, 8, ctypes.cast(ctypes.create_string_buffer(8), pointer))
        if "step" in order_in:
            state["epoch"] -= int(order_in.pop("step") * 1e9)
        state.update(order_in)
    os._exit(0)


# ------------------------------------------------------------------------------ host side

class Camera:
    def __init__(self, library, xml):
        self.process = subprocess.Popen([sys.executable, __file__, "--camera", library, xml],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, encoding="utf-8")
        assert self.process.stdout.readline().strip() == "ready"

    def tell(self, **order):
        self.process.stdin.write(json.dumps(order) + "\n")
        self.process.stdin.flush()

    def stop(self):
        self.process.stdin.close()
        self.process.wait(5)


class Queue:
    """Source for the unmodified Collector: hands it exactly the frames the study received."""
    kind, is_open = "study", True

    def __init__(self):
        self.items = []

    # part() executes TriggerSoftware itself, after the latch, so trigger() has nothing to do.
    open = close = check = drain = trigger = lambda self: None

    def next(self, timeout):
        return self.items.pop(0) if self.items else None


class Line:
    def __init__(self, producer, camera, folder, software):
        from harvesters.core import Harvester
        import collector
        from sources import Frame, _configure
        self.Frame, self.configure, self.camera, self.folder = Frame, _configure, camera, folder
        self.software = software
        self.harvester = Harvester()
        self.harvester.add_file(producer, check_existence=True)
        self.harvester.update()
        self.queue = Queue()
        (folder / "armed.json").write_text("{}", encoding="utf-8")
        self.current = collector.Collector(self.queue, collector.Spool(folder), trigger="software" if software else "hardware")
        self.last_id = self.last_pair = None
        self.trips, self.rows, self.number = [], [], 0
        self.session = (int.from_bytes(os.urandom(4), "big") >> 1) << 32   # signed 64-bit register
        self.foreign = dict.fromkeys(JUDGES, 0)
        self.ia = self.harvester.create({"serial_number": SERIAL})
        self.nodes = self.ia.remote_device.node_map
        self.nodes.Width.value = 256
        self.nodes.Height.value = 256
        self.configure(self.nodes, {"trigger": "software" if software else "hardware", "trigger_line": "Line0"})
        self.ia.num_buffers = 4
        self.ia.start()

    def reopen_stream(self):
        """A new stream on a new UDP port; the collector starts with no memory of earlier parts."""
        import collector
        self.ia.stop()
        self.ia.start()
        self.last_id = self.last_pair = None
        self.current = collector.Collector(self.queue, collector.Spool(self.folder), trigger=self.current.trigger)
        self.current.step(0)

    def latch(self):
        before = time.monotonic_ns()
        self.nodes.TimestampLatch.execute()
        while not self.nodes.TimestampLatch.is_done():
            pass
        value = self.nodes.TimestampLatchValue.value
        after = time.monotonic_ns()
        self.trips.append((after - before) / 1e6)
        return value, before, after

    def barrier(self):
        """T0 and whether the camera clock ran evenly since the previous latch."""
        value, before, after = self.latch()
        even = True
        if self.last_pair:
            old, old_before, old_after = self.last_pair
            low, high = before - old_after, after - old_before
            slack = 200_000 + high // 1000     # 0.2 ms and 0.1 %
            even = value > old and low - slack <= value - old <= high + slack
        self.last_pair = value, before, after
        return value, even

    def part(self, edges=((.02, None, True),), window=.25, during=None):
        """One trigger occurrence. edges: (seconds after arming, fault, whether the camera fires)."""
        self.number += 1
        token = f"t-{self.number}"
        armed = time.monotonic()
        (self.folder / ".a").write_text(json.dumps(dict(part=self.number, token=token, armedAt=armed,
                                                        deadlineAt=armed + window)), encoding="utf-8")
        os.replace(self.folder / ".a", self.folder / "armed.json")
        self.current.step(0)
        mine = self.session + self.number
        self.nodes.OccurrenceMark.value = mine
        exposures = self.nodes.ExposureCount.value
        t0, even = self.barrier()
        e0 = self.nodes.LineEdgeCount.value
        start = time.monotonic()
        if self.software:
            self.camera.tell(plan=[fault for _, fault, _ in edges], carried=mine)
            for _ in edges:
                self.nodes.TriggerSoftware.execute()
        else:
            self.camera.tell(edges=[(start + at, fault, fires) for at, fault, fires in edges], carried=mine)
        if during:
            during()
        latch, order, gap = [], [], False
        marked, owner = {"start": [], "accept": [], "carried": []}, {}
        while time.monotonic() < armed + window:
            buffer = self.ia.try_fetch(timeout=.005)
            if buffer is None:
                self.current.step(0)
                continue
            arrived, stamp, number = time.monotonic(), buffer.timestamp_ns, buffer.frame_id
            truth, _, *marks = struct.unpack_from("<QQQQQ", buffer.payload.components[0].data.tobytes())
            buffer.queue()
            self.queue.items.append(self.Frame(arrived=arrived, jpeg=struct.pack("<Q", truth),
                                               device_seconds=stamp / 1e9, frame_id=number))
            self.current.step(0)
            consecutive = self.last_id is None or number == self.last_id % 65535 + 1
            gap = gap or not consecutive
            self.last_id = number
            order.append(truth)
            owner[truth] = marks[-1]
            for photos, value in zip(marked.values(), marks):
                if value == mine:
                    photos.append(truth)
            t1, still = self.barrier()
            even = even and still
            if t0 < stamp <= t1:
                latch.append(truth)
        e1 = self.nodes.LineEdgeCount.value
        exposures = self.nodes.ExposureCount.value - exposures
        # Closing: withdraw the token, then look at what each judge would send as this part's photo.
        delivered = self.folder / f"{token}.jpg"
        spoiled = (self.folder / f"{token}.ambiguous").exists() or (self.folder / f"{token}.untimed").exists()
        photo = struct.unpack("<Q", delivered.read_bytes())[0] if delivered.exists() and not spoiled else None
        (self.folder / "armed.json").write_text("{}", encoding="utf-8")
        self.current.step(0)
        closed = time.monotonic_ns()
        answers = {"current": photo, "order": order[0] if len(order) == 1 and not gap else None,
                   "bare": latch[0] if len(latch) == 1 else None,
                   "latch": latch[0] if len(latch) == 1 and even and (self.software or e1 - e0 == 1) else None,
                   **{judge: photos[0] if len(photos) == 1 and exposures == 1 else None
                      for judge, photos in marked.items()}}
        row = {judge: "recheck" if truth is None else
               "pass" if armed * 1e9 <= truth <= closed else "WRONG" for judge, truth in answers.items()}
        for judge, truth in answers.items():
            self.foreign[judge] += row[judge] == "pass" and owner[truth] != mine
        self.rows.append(row)
        return row


NONE = ()
LOST = ((.02, "drop", True),)       # B was triggered, but its own photo never arrives
LATE = ((.20, None, True),)         # A is exposed 50 ms before it closes
JUDGES = ("current", "order", "bare", "latch", "start", "accept", "carried")
SCENARIOS = {}


def scenario(function):
    SCENARIOS[function.__name__] = function
    return function


def warm(line, count=7):
    for _ in range(count):
        line.part()


@scenario
def normal(line, camera):
    warm(line, 20)


@scenario
def late_photo(line, camera):
    """X1: constant delay; A is exposed just before its deadline, B gets no photo of its own."""
    camera.tell(delay=.12)
    warm(line)
    for following in (NONE, LOST, NONE, LOST):
        line.part(edges=LATE)
        line.part(edges=following)
        line.part()
        line.part()


@scenario
def late_photo_then_own(line, camera):
    """As above, but B is photographed as well: A's photo arrives first and must not cost B its pass."""
    camera.tell(delay=.12)
    warm(line)
    for _ in range(3):
        line.part(edges=LATE)
        line.part()
        line.part()


@scenario
def always_one_part_late(line, camera):
    """The delay exceeds the part interval: every photo arrives during the next part."""
    camera.tell(delay=.30)
    warm(line, 16)


@scenario
def frame_lost(line, camera):
    warm(line)
    for fault in ("drop", "partial"):
        line.part(edges=((.02, fault, True),))
        line.part()
        line.part()


@scenario
def trigger_missed(line, camera):
    warm(line)
    line.part(edges=NONE)
    line.part()
    line.part(edges=((.02, None, False),))      # edge counted, no exposure
    line.part()


@scenario
def two_triggers(line, camera):
    warm(line)
    line.part(edges=((.02, None, True), (.08, None, True)))
    line.part()
    line.part(edges=((.02, "drop", True), (.08, None, True)))
    line.part()
    line.part(edges=((.02, None, True), (.08, "drop", True)))
    line.part()


def after_late(line, camera, order=None, following=LOST):
    """A's photo is still under way when `order` changes the camera; B gets no photo of its own."""
    during = (lambda: (time.sleep(.22), camera.tell(**order), time.sleep(.01))) if order else None
    line.part(edges=LATE, during=during)
    line.part(edges=following)
    line.part()


@scenario
def stream_reopened(line, camera):
    """The camera kept A's frame and sends it into the stream opened after a reconnect."""
    warm(line)
    for following in (NONE, LOST):
        line.part(edges=((.02, "hold", True),))
        line.reopen_stream()
        line.part(edges=following, during=lambda: (time.sleep(.05), camera.tell(release=True)))
        line.part()


@scenario
def software_reopened(line, camera):
    """X2: A's command is answered after the collector restarted and fired for B."""
    warm(line)
    for _ in range(2):
        line.part(edges=((0, "hold", True),))
        line.reopen_stream()
        line.part(edges=((0, "drop", True),), during=lambda: (time.sleep(.05), camera.tell(release=True)))
        line.part()


@scenario
def clock_restarts(line, camera):
    camera.tell(delay=.12)
    warm(line)
    after_late(line, camera, dict(reboot=True))
    line.part()


@scenario
def clock_steps_back(line, camera):
    """A clock correction (PTP) of 0.1 s between A's exposure and B's latch."""
    camera.tell(delay=.12)
    warm(line)
    after_late(line, camera, dict(step=-.1))
    line.part()


@scenario
def latch_not_executed(line, camera):
    camera.tell(delay=.12)
    warm(line)
    camera.tell(stuck_latch=True)
    line.part(edges=LATE)
    line.part(edges=LOST)
    camera.tell(stuck_latch=False)
    line.part()
    line.part()


@scenario
def stamped_when_sent(line, camera):
    """The camera stamps a frame when it sends it, not when it exposes it."""
    camera.tell(delay=.12, stamp="sent")
    warm(line)
    after_late(line, camera)


@scenario
def frame_number_wraps(line, camera):
    warm(line, 2)
    burst = [(.002 * i, None, True) for i in range(1, 160, 4)]
    for _ in range(4):
        line.part(edges=burst, window=.5)
    warm(line, 12)


@scenario
def pending_trigger(line, camera):
    """A's trigger is accepted before B is armed and exposed after; B's own edge is ignored."""
    warm(line, 2)
    camera.tell(start_delay=.15)
    line.part(edges=((.20, None, True),))
    line.part(edges=((.15, None, False),))
    camera.tell(start_delay=0)
    warm(line, 2)


def run_one(name, library, producer, xml):
    sys.path[:0] = [str(ROOT / "integrations/collector"), str(ROOT / "integrations/gateway")]
    camera = Camera(library, xml)
    try:
        with tempfile.TemporaryDirectory() as folder:
            line = Line(producer, camera, Path(folder), name.startswith("software"))
            SCENARIOS[name](line, camera)
            trips = sorted(line.trips)
            print(json.dumps(dict(scenario=name, parts=len(line.rows), latch_ms=dict(
                n=len(trips), median=round(statistics.median(trips), 2), p99=round(trips[int(len(trips) * .99)], 2),
                worst=round(trips[-1], 2)), last_id=line.last_id,
                **{judge: {k: sum(r[judge] == k for r in line.rows) for k in ("pass", "recheck", "WRONG")}
                   for judge in JUDGES},
                foreign=line.foreign,
                sequence={judge: "".join(r[judge][0] for r in line.rows) for judge in JUDGES})),
                flush=True)
    finally:
        camera.stop()
    os._exit(0)   # the producer may hang while it unloads


def main(library, producer, xml, names):
    with tempfile.TemporaryDirectory() as folder:
        changed = Path(folder) / "camera.xml"
        for name in names or SCENARIOS:
            changed.write_text(extended(Path(xml).read_text(encoding="utf-8"), name.startswith("software")),
                               encoding="utf-8")
            result = subprocess.run([sys.executable, __file__, "--one", name, library, producer, str(changed)],
                                    capture_output=True, text=True, encoding="utf-8", timeout=90)
            print(result.stdout.strip() or f"{name}: failed\n{result.stderr[:1500]}\n...\n{result.stderr[-300:]}", flush=True)


if __name__ == "__main__":
    if sys.argv[1] == "--camera":
        camera_process(*sys.argv[2:4])
    elif sys.argv[1] == "--one":
        run_one(*sys.argv[2:6])
    else:
        main(*sys.argv[1:4], sys.argv[4:])
