"""Experiments for docs/rebuild/design-capture-code-in-photo-2026-12-22.md. Not part of the product or its tests.

Question: what does a part code read INSIDE the inspection photo prove about that photo?

`reader`  gives generated photos to the product's own reader (integrations/collector/part_code.py) and prints
          the code it returns next to whose surface the photo shows. Needs zxing-cpp.
`video`   encodes part A, then part B as H.264, drops the slices with B's surface and decodes the rest. Needs av too.
`orders`  runs orders of events against three rules. SYMBOLIC: no image, no reader, no camera and no server. Every
          device answer is written down by the experimenter, so the counts say which order needs which condition.
          They are not a result about any device, and nothing here says how often an order happens.

What the experimenter knows (`Shot`, `Scan`, `Step`: real part, real occurrence, defect) and what the devices report
(`Seen`) are different types, and a rule is only ever given `Seen`. Four outcomes are counted apart, and one pass can
count in several: the photo is of another occurrence, the photo is of another part, the part is defective, and a photo
that shows a defect ends without a stored reject.

Usage: python -m pytest scripts/rebuild/code_in_photo_study.py -q -s        (orders only)
       uv run --no-project --python 3.13 --with zxing-cpp==3.0.0 --with pillow==13.0.0 --with numpy --with av \
         python scripts/rebuild/code_in_photo_study.py [reader] [video] [orders]
"""
from __future__ import annotations

from collections import deque
from dataclasses import dataclass, replace
from fractions import Fraction
from io import BytesIO
from pathlib import Path
import re
import sys

import numpy as np
from PIL import Image

try:
    import zxingcpp as zx
except ImportError:      # only `reader` and `video` need it
    zx = None

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "integrations" / "collector"))
import part_code  # noqa: E402

SIZE = (960, 544)
CODE_AT, FACE = (60, 60), (slice(300, 500), slice(60, 900))


def scene(code, defective, kind="DataMatrix", at=CODE_AT):
    """A part: its code above, its surface below. A defect is a dark block on the surface."""
    pixels = np.full((SIZE[1], SIZE[0]), 235, np.uint8)
    pixels[FACE] = 170
    if code:
        symbol = np.asarray(zx.write_barcode_to_image(zx.create_barcode(code, getattr(zx.BarcodeFormat, kind)), scale=5))
        symbol = symbol[:, :, 0] if symbol.ndim == 3 else symbol
        pixels[at[1]:at[1] + symbol.shape[0], at[0]:at[0] + symbol.shape[1]] = symbol
    if defective:
        pixels[380:420, 440:520] = 20
    return pixels


def jpeg(pixels):
    out = BytesIO()
    Image.fromarray(pixels.astype(np.uint8)).save(out, format="JPEG", quality=90)
    return out.getvalue()


def defect_seen(pixels):
    return float(pixels[385:415, 445:515].mean()) < 95


def symbols(data):
    """Every readable symbol with its place: what a proof has to count. The product returns a set of values."""
    with Image.open(BytesIO(data)) as image:
        found = zx.read_barcodes(image.convert("L"), formats=(zx.BarcodeFormat.DataMatrix, zx.BarcodeFormat.QRCode,
                                                              zx.BarcodeFormat.Code128))
    return [(s.text, s.position.top_left.x, s.position.top_left.y) for s in found if s.valid]


def reader():
    a, b = scene("A-0001", False), scene("B-0002", True)
    torn = a.copy()
    torn[272:] = b[272:]
    neighbour = scene("A-0001", True, at=(700, 60))      # B lies in the inspected place, A's code at the edge
    ruined = scene("B-0002", True)[CODE_AT[1]:CODE_AT[1] + 90, CODE_AT[0]:CODE_AT[0] + 90].copy()
    ruined[20:60, 10:70] = 128                            # B's own code is scratched
    neighbour[CODE_AT[1]:CODE_AT[1] + 90, CODE_AT[0]:CODE_AT[0] + 90] = ruined
    twice = np.minimum(scene("A-0001", False), scene("A-0001", True, at=(700, 60)))
    cases = [("one part", a), ("upper rows A, lower rows B", torn), ("B in place with a scratched code, A beside it", neighbour),
             ("the same code printed twice", twice)]
    for share in (0.9, 0.8, 0.7, 0.6, 0.5):
        cases.append((f"blend of {share:.0%} A (good) and {1 - share:.0%} B (defective)", share * a + (1 - share) * b))
    for name, pixels in cases:
        data = jpeg(pixels)
        print(f"  {name:58s} product reads {part_code.decode(data)}  symbols {symbols(data)}")


def video():
    import av
    av.logging.set_level(av.logging.PANIC)
    a, b = scene("A-0001", False), scene("B-0002", True)
    encoder = av.CodecContext.create("libx264", "w")
    encoder.width, encoder.height, encoder.pix_fmt, encoder.time_base = *SIZE, "yuv420p", Fraction(1, 25)
    encoder.options = {"preset": "veryfast", "tune": "zerolatency", "x264-params": "slices=8:annexb=1:keyint=250:scenecut=0"}
    encoder.gop_size = 250
    packets = []
    for index, pixels in enumerate([a] * 5 + [b] * 5):
        frame = av.VideoFrame.from_ndarray(np.repeat(pixels[:, :, None], 3, 2), format="rgb24").reformat(format="yuv420p")
        frame.pts, frame.pict_type = index, 0
        packets += [bytes(p) for p in encoder.encode(frame)]
    packets += [bytes(p) for p in encoder.encode(None)]
    for name, lost in (("nothing lost", False), ("lower slices of the first B picture lost", True)):
        decoder = av.CodecContext.create("h264", "r")
        pictures = []
        for index, packet in enumerate(packets):
            if lost and index == 5:
                units = [u for u in re.split(rb"(?=\x00\x00\x00\x01|(?<!\x00)\x00\x00\x01)", packet) if u]
                coded = [u for u in units if u.lstrip(b"\x00")[1] & 31 in (1, 5)]
                packet = b"".join(u for u in units if u not in coded[len(coded) // 2:])
            pictures += [(f.to_ndarray(format="gray"), f.is_corrupt) for f in decoder.decode(av.Packet(packet))]
        pictures += [(f.to_ndarray(format="gray"), f.is_corrupt) for f in decoder.decode(None)]
        for index in (4, 5, 9):
            if index < len(pictures):
                pixels, corrupt = pictures[index]
                print(f"  {name:42s} picture {index}: code {part_code.decode(jpeg(pixels))[0]}, "
                      f"B's defect visible {defect_seen(pixels)}, decoder marks it corrupt {bool(corrupt)}")


@dataclass(frozen=True, eq=False)
class Shot:
    """One real exposure. `visible`: a defect can be seen in it (steady light, right pose). `misread`: a wrong valid code."""
    part: str
    occurrence: int
    defective: bool = False
    visible: bool = True
    misread: str | None = None

    @property
    def shows_defect(self):
        return self.defective and self.visible


@dataclass(frozen=True)
class Scan:
    """One answer of the separate reader: made in `occurrence`, reported as `claims` when the device says otherwise."""
    part: str
    occurrence: int
    claims: int | None = None


@dataclass(frozen=True)
class Step:
    """One occurrence. `shots`: real exposures since the previous close. `photos`, `scans`: what reached the PC in time,
    `late`: what reached it after the close. `lost`: photos the device itself reports as lost."""
    occurrence: int
    part: str | None = None
    defective: bool = False
    shots: tuple = ()
    photos: tuple = ()
    scans: tuple = ()
    late: tuple = ()
    lost: int = 0
    kind: str = "part"            # part, empty (nothing at the station), resend, restore (server put back from a backup)
    restarted: bool = False
    reply_lost: bool = False      # the number was registered, the confirmation never came back


@dataclass(frozen=True)
class Seen:
    """All a rule may know. A photo is (handle, code, model says reject); a handle says nothing about its origin."""
    occurrence: int
    kind: str
    photos: tuple
    answers: tuple
    late: tuple
    exposed: int
    lost: int
    restarted: bool
    reply_lost: bool


def report(step):
    def photos(shots):
        return tuple((id(s), s.misread or s.part, s.shows_defect) for s in shots)
    answers = tuple((s.part, s.occurrence if s.claims is None else s.claims) for s in step.scans)
    return Seen(step.occurrence, step.kind, photos(step.photos), answers, photos(step.late), len(step.shots), step.lost,
                step.restarted, step.reply_lost)


class Listed:
    """Conditions 1 to 4 of the market comparison. They do not say what happens to a photo left over."""

    def __init__(self):
        self.photos, self.answers, self.judged, self.rejects = deque(), deque(), set(), set()

    def keep(self, photos):
        self.rejects |= {handle for handle, _, reject in photos if reject}

    def step(self, seen):
        self.photos += seen.photos
        self.answers += seen.answers
        if seen.kind == "restore":
            self.judged.clear()
        if seen.kind in ("empty", "restore"):
            return None
        number = self.answers.popleft()[0] if self.answers else None
        photo = self.photos.popleft() if self.photos else None
        self.photos += seen.late
        if photo is None:
            return "recheck", None
        self.keep([photo])
        good = photo[1] == number and number not in self.judged and not photo[2]
        self.judged.add(photo[1])
        return ("pass" if good else "recheck"), photo[0]


class First(Listed):
    """The first edition without its occurrence number, as its table was made. After a restore a person reopens it."""

    def __init__(self):
        super().__init__()
        self.spent, self.closed = set(), False

    def step(self, seen):
        self.keep(seen.photos + seen.late)
        if seen.kind == "restore":
            self.spent.clear()
            return None
        if seen.kind == "empty":
            self.closed = self.closed or bool(seen.photos or seen.answers)
            return None
        self.photos += seen.photos
        self.answers += seen.answers
        single = len(self.photos) == 1 and len(self.answers) == 1
        number = self.answers.popleft()[0] if self.answers else None
        photo = self.photos.popleft() if self.photos else None
        first = number not in self.spent
        self.spent.add(number)
        if photo is None:
            return "recheck", None
        good = photo[1] == number and first and single and not self.closed and not photo[2]
        return ("pass" if good else "recheck"), photo[0]


class Second(Listed):
    """The second edition. `without` leaves one condition out, to show what that condition is for."""

    def __init__(self, without=None):
        super().__init__()
        self.without, self.register, self.rejected = without, set(), set()
        self.open, self.reconciled = True, True

    def step(self, seen):
        if seen.kind == "resend":
            return None                                   # the stored outcome again: nothing new is decided
        decided = self.decide(seen)
        self.take(seen.late)                              # after the decision: it cannot have known them
        return decided

    def take(self, photos):
        self.keep(photos)
        self.rejected |= {code for _, code, reject in photos if reject}

    def decide(self, seen):
        self.take(seen.photos)
        if seen.kind == "restore":
            self.register.clear()
            self.reconciled = self.without == "reconcile"
            return None
        if seen.kind == "empty":
            self.open = not (seen.photos or seen.answers)
            self.register |= {code for _, code, _ in seen.photos}
            return None
        number, claimed = seen.answers[0] if len(seen.answers) == 1 else (None, None)
        first = number is not None and number not in self.register
        self.register |= {number} | {code for _, code, _ in seen.photos}
        if seen.restarted and self.without != "restart":
            self.open = False
        facts = dict(
            session=self.open and self.reconciled,
            occurrence=claimed == seen.occurrence or self.without == "occurrence",
            register=(first and not seen.reply_lost) or self.without == "register",
            counts=(seen.exposed == 1 and seen.lost == 0) or self.without == "counts",
            photo=len(seen.photos) == 1 and seen.photos[0][1] == number and number not in self.rejected)
        handle = seen.photos[0][0] if seen.photos else None
        if all(facts.values()):
            return "pass", handle
        if not (facts["occurrence"] and facts["photo"] and facts["counts"]):
            self.open = False                             # something did not fit: an empty cycle has to come first
        return "recheck", handle


KEYS = ("pass", "recheck", "other occurrence", "other part", "defect", "reject lost")


def score(steps, rule):
    """The experimenter's side: compares what the rule decided with what really happened."""
    count = dict.fromkeys(KEYS, 0)
    shots = {id(s): s for step in steps for s in step.shots + step.photos + step.late}
    for step in steps:
        decided = rule.step(report(step))
        if decided is None:
            continue
        verdict, handle = decided
        if verdict == "recheck":
            count["recheck"] += 1
            continue
        shot = shots[handle]
        wrong = {"other occurrence": shot.occurrence != step.occurrence, "other part": shot.part != step.part,
                 "defect": step.defective}
        for key, value in wrong.items():
            count[key] += value
        count["pass"] += not any(wrong.values())
    count["reject lost"] = sum(s.shows_defect and handle not in rule.rejects for handle, s in shots.items())
    return tuple(count[key] for key in KEYS)


def good(n, **changes):
    shot = Shot(f"P{n}", n)
    return Step(**{**dict(occurrence=n, part=f"P{n}", shots=(shot,), photos=(shot,), scans=(Scan(f"P{n}", n),)), **changes})


def behind(photo, number, rewrites=False, counted=True):
    """Four parts, the first one defective. Photo and/or number are those of the part before.
    `counted`: every new item is replaced by an old one. Otherwise one old item comes first and all others follow."""
    shots = [Shot("P0", 0)] + [Shot(f"P{n}", n, defective=n == 1) for n in range(1, 5)]
    scans = [Scan("P0", 0)] + [Scan(f"P{n}", n) for n in range(1, 5)]
    steps = [Step(0, kind="empty")]
    for n in range(1, 5):
        if counted:
            photos, answers = (shots[n - photo],), (scans[n - number],)
        else:
            photos = ((shots[0],) if photo and n == 1 else ()) + (shots[n],)
            answers = ((scans[0],) if number and n == 1 else ()) + (scans[n],)
        if rewrites:
            answers = tuple(replace(a, claims=n) for a in answers)
        steps.append(Step(n, f"P{n}", n == 1, (shots[n],), photos, answers))
    return steps


def all_orders():
    empty = Step(0, kind="empty")
    old, bad = Shot("P1", 1), Shot("P1", 2, defective=True)
    before, bad_now = Shot("P1", 0), Shot("P1", 1, defective=True)
    dark, dull = Shot("P1", 0, defective=True, visible=False), Shot("P1", 1, defective=True, visible=False)
    again = Shot("P1", 1)
    started_behind = behind(True, True, counted=False)
    first = started_behind[1]
    started_behind[0] = Step(0, kind="empty", photos=first.photos[:1], scans=first.scans[:1])
    started_behind[1] = replace(first, photos=first.photos[1:], scans=first.scans[1:])
    b = Shot("P2", 2, defective=True)
    left = Shot("P0", 0)
    answer, retry, once = (Scan("P1", 1),), Shot("P1", 2), good(1)
    returned = Step(2, "P1", True, (bad,), (old,), (Scan("P1", 2),), late=(bad,))
    here = dict(occurrence=1, part="P1", scans=answer)
    return {
        "normal": [empty] + [good(n) for n in range(1, 6)],
        "photo_behind": behind(True, False),
        "number_behind": behind(False, True),
        "both_behind_at_start": started_behind,
        "both_one_extra_later": behind(True, True, counted=False),
        "both_replaced": behind(True, True),
        "both_replaced_reader_relabels": behind(True, True, rewrites=True),
        "timeout_damage_return": [empty, Step(1, "P1", False, (old,), (), answer), empty, returned],
        "before_pc_ran_found_empty": [replace(empty, photos=(before,)),
                                      Step(**here, defective=True, shots=(bad_now,), photos=(bad_now,))],
        "before_pc_ran_arrives_later": [empty, Step(**here, defective=True, shots=(bad_now,), photos=(before,), late=(bad_now,))],
        "unlit_before_registration": [empty, Step(**here, defective=True, shots=(dark, bad_now), photos=(dark,), lost=1)],
        "same_part_same_state": [empty, Step(**here, shots=(before, again), photos=(before,), lost=1)],
        "old_photo_misread": [empty, Step(**here, defective=True, shots=(bad_now,),
                                          photos=(Shot("P0", 0, misread="P1"),), late=(bad_now,))],
        "second_answer_late": [empty, good(1), Step(2, "P2", True, (b,), (b,), (Scan("P1", 1), Scan("P2", 2))), good(3)],
        "device_restart": [empty, good(1), Step(2, "P2", True, (b,), (left,), (Scan("P0", 0, claims=2),), late=(b,), restarted=True),
                           good(3), Step(3, kind="empty"), good(4)],
        "registration_reply_lost": [empty, Step(**here, reply_lost=True), good(2, part="P1", shots=(retry,), photos=(retry,),
                                                                              scans=(Scan("P1", 2),))],
        "sent_twice": [empty, once, replace(once, kind="resend")],
        "restored_backup": [empty, Step(1, "P1", False, (old,), (old,), answer), Step(1, kind="restore"), Step(1, kind="empty"), returned],
        "two_exposures_one_lost": [empty, Step(**here, defective=True, shots=(bad_now, dull), photos=(dull,), lost=1)],
        "two_exposures_one_late": [empty, Step(**here, defective=True, shots=(dull, bad_now), photos=(dull,), late=(bad_now,))],
    }


def orders():
    print("  symbolic input; pass / recheck / other occurrence / other part / defect / reject lost")
    print(f"  {'order':32s} {'listed':>15s} {'first edition':>15s} {'second edition':>15s}")
    table = {}
    for name, steps in all_orders().items():
        table[name] = [score(steps, rule()) for rule in (Listed, First, Second)]
        print(f"  {name:32s} " + " ".join(f"{'/'.join(map(str, row)):>15s}" for row in table[name]))
    print("  second edition with one condition left out: orders that then pass wrongly in addition")
    needed = {}
    for condition in ("occurrence", "register", "counts", "restart", "reconcile"):
        needed[condition] = [name for name, steps in all_orders().items()
                             if sum(score(steps, Second(condition))[2:5]) > sum(table[name][2][2:5])]
        print(f"  {condition:12s} {', '.join(needed[condition]) or '-'}")
    return table, needed


def test_orders():
    table, needed = orders()
    still_wrong = {name for name, row in table.items() if sum(row[2][2:5])}
    # Each breaks an assumption the server cannot check: an honest reader, no earlier exposure, a correct reading.
    assert still_wrong == {"both_replaced_reader_relabels", "before_pc_ran_arrives_later", "old_photo_misread"}
    assert all(needed.values())
    assert table["normal"][2] == (5, 0, 0, 0, 0, 0)


def test_a_rule_never_gets_the_truth():
    truth = {"part", "defective", "shots", "visible", "misread"}
    assert not truth & set(Seen.__dataclass_fields__)
    seen = report(all_orders()["old_photo_misread"][1])
    assert seen.photos[0][1] == "P1" and all(not isinstance(value, (Shot, Scan)) for value in seen.photos[0])


if __name__ == "__main__":
    for part in sys.argv[1:] or ("reader", "video", "orders"):
        print(part)
        {"reader": reader, "video": video, "orders": orders}[part]()
