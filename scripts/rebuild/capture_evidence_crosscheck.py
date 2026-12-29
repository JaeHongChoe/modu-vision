"""Additional fixed schedules for capture_evidence_study, with its camera and judges.

Use the same three arguments under unshare -rn. No random generator. Times are seconds.
Except for foreign_pulse and before_e0, WRONG uses the original embedded host-time oracle unchanged.
"""
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import capture_evidence_study as study


class TracedLine(study.Line):
    """Diagnostic offsets only. Judges still see the original inputs."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.start = time.monotonic_ns()

        class FrameLog(list):
            def append(log, frame):
                truth = int.from_bytes(frame.jpeg, "little")
                print("exposed ms", (truth - self.start) / 1e6, "stamp ms",
                      (frame.device_seconds * 1e9 - self.start) / 1e6, flush=True)
                super().append(frame)

        self.queue.items = FrameLog()

    def part(self, *args, **kwargs):
        print("arm ms", (time.monotonic_ns() - self.start) / 1e6, flush=True)
        return super().part(*args, **kwargs)

    def barrier(self):
        t, even = super().barrier()
        print("latch ms", (t - self.start) / 1e6,
              "even", even, flush=True)
        return t, even


def baseline(line):
    line.barrier()
    time.sleep(.1)
    assert line.barrier()[1]


def release(camera, delay=.15):
    time.sleep(delay)
    camera.tell(release=True)


def retained(line, camera, reset):
    baseline(line)
    line.part(edges=((.1, "hold", True),))
    started = time.monotonic()
    line.reopen_stream()
    elapsed = time.monotonic() - started
    # Device clock changes before the new pair of opening latches. Old leader keeps old time.
    shift = (-.5 if line.software else -.4) - elapsed if reset else 0
    print("reopen_s", elapsed, "step_s", shift, flush=True)
    camera.tell(step=shift)
    time.sleep(.02)
    baseline(line)
    line.part(edges=study.LOST, window=.45, during=lambda: release(camera, .25))


def same_epoch(line, camera):
    retained(line, camera, False)


def new_epoch(line, camera):
    retained(line, camera, True)


def software_new_epoch(line, camera):
    # Software fires immediately, ignoring the .1 offset.
    retained(line, camera, True)


def between_latches(line, camera):
    baseline(line)

    def change():
        camera.tell(step=.25)
        time.sleep(.18)
        camera.tell(step=-.25)

    line.part(edges=((.1, "hold", True),), during=change)
    line.part(edges=study.LOST, during=lambda: release(camera, .18))


def stalled_read(line, camera):
    baseline(line)
    latch = line.latch

    def stall_once():
        value, before, _ = latch()
        time.sleep(.55)  # host preempted before sampling 'after' on A
        line.latch = latch
        after = time.monotonic_ns()
        line.trips[-1] = (after - before) / 1e6
        return value, before, after

    line.latch = stall_once

    def change():
        time.sleep(.34)
        camera.tell(step=-.48)

    line.part(edges=((.03, "hold", True),), window=.97, during=change)
    line.part(edges=study.LOST, window=.55, during=lambda: release(camera, .35))


def resend_stamp(line, camera):
    baseline(line)
    line.part(edges=((.1, "hold", True),))

    def replay():
        time.sleep(.1)
        camera.tell(stamp="sent", release=True)
        time.sleep(.05)
        camera.tell(stamp="exposure")

    line.part(edges=study.LOST, during=replay)


def foreign_pulse(line, camera):
    baseline(line)
    # Only A schedules an edge. Its pulse arrives in B while B's own pulse is absent.
    line.part(edges=((.36, None, True),))
    row = line.part(edges=study.NONE)
    mark_foreign(row)


def before_e0(line, camera):
    baseline(line)
    line.part(edges=study.NONE)
    barrier = line.barrier

    def gap():
        result = barrier()
        line.barrier = barrier
        # An unrelated pulse fires after B's T0 but before E0. B's own edge is ignored.
        camera.tell(edges=[(time.monotonic(), None, True)])
        time.sleep(.04)
        return result

    line.barrier = gap
    row = line.part(edges=((.01, None, False),), during=lambda: time.sleep(.07))
    mark_foreign(row)


def mark_foreign(row):
    # Ownership oracle: only the foreign pulse fired the camera. Keep the original verdicts visible.
    print("time-only:", row, flush=True)
    for judge, result in row.items():
        if result == "pass":
            row[judge] = "WRONG"


def second_in_flight(line, camera):
    baseline(line)
    line.part(edges=((.02, None, True), (.18, "hold", True)))
    line.part(edges=study.NONE, during=lambda: release(camera))


EXTRA = {f.__name__: f for f in (same_epoch, new_epoch, software_new_epoch, between_latches,
                                  stalled_read, resend_stamp, foreign_pulse, before_e0, second_in_flight)}


if __name__ == "__main__":
    study.Line = TracedLine
    study.SCENARIOS.update(EXTRA)
    if sys.argv[1] == "--one":
        study.run_one(*sys.argv[2:6])
    else:
        library, producer, xml = sys.argv[1:4]
        with tempfile.TemporaryDirectory() as folder:
            changed = Path(folder) / "camera.xml"
            for name in sys.argv[4:] or EXTRA:
                changed.write_text(study.extended(Path(xml).read_text(encoding="utf-8"), name.startswith("software")),
                                   encoding="utf-8")
                subprocess.run([sys.executable, __file__, "--one", name, library, producer, str(changed)],
                               check=True, timeout=90)
