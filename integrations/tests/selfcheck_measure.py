"""TEMPORARY: five pictures by software trigger to verify the camera clock, on Aravis's fake GigE camera."""
import sys, time, statistics
sys.path.insert(0, "integrations/tests")
from test_gige import FakeCamera, source, PRODUCER, SERIAL
from collector import Clock

MISSED = [0, 0]

def five(src, clock, gap):
    begun, times = time.monotonic(), []
    for n in range(20):
        time.sleep(gap)
        t = time.monotonic(); src.trigger(); frame = src.next(.5); MISSED[1] += 1
        if frame is None:
            MISSED[0] += 1; continue
        clock.captured(frame); times.append((time.monotonic() - t) * 1000)
        if clock.trusted():
            break
    return n + 1, (time.monotonic() - begun) * 1000, times

fake = FakeCamera().start()
try:
    for exposure, gap in ((2000, 0), (10000, 0), (40000, 0), (10000, .05), (10000, .1)):
        totals, counts, opens, MISSED[:] = [], [], [], [0, 0]
        for _ in range(4):
            src = source(trigger="software", pixel_format="Mono8", exposure_us=exposure)
            t = time.monotonic(); src.open(); opens.append(time.monotonic() - t)
            try:
                for _ in range(5):
                    n, total, times = five(src, Clock(), gap); totals.append(total); counts.append(n)
            finally:
                src.close()
        print(f"SELF exposure_us={exposure} gap_ms={gap * 1000:.0f} triggers={MISSED[1]} unanswered={MISSED[0]} checks={len(totals)} pictures={min(counts)}..{max(counts)} "
              f"total_ms median={statistics.median(totals):.0f} max={max(totals):.0f} open_s={statistics.median(opens):.2f}")
finally:
    fake.stop()
print('SELF now the trigger change', flush=True)

# Change the trigger while the acquisition runs, as the collector would after the check.
fake = FakeCamera().start()
from harvesters.core import Harvester
import sources
h = Harvester(); h.add_file(PRODUCER, check_existence=True); h.update()
ia = h.create({"serial_number": SERIAL}); nm = ia.remote_device.node_map
sources._configure(nm, dict(trigger="software", pixel_format="Mono8"))
ia.num_buffers = 4; ia.start()
def shot():
    nm.TriggerSoftware.execute(); end = time.monotonic() + 2
    while time.monotonic() < end:
        b = ia.try_fetch(timeout=.01)
        if b is not None:
            at, dev = time.monotonic(), sources._device_seconds(b); b.queue(); return at - dev
try:
    print("SELF lags before", [round(shot() * 1000, 2) for _ in range(5)] and "ok")
    a = shot()
    for name, value in (("TriggerSource", "Line1"), ("TriggerMode", "Off"), ("TriggerMode", "On"), ("TriggerSource", "Software")):
        t = time.monotonic()
        try:
            getattr(nm, name).value = value; print(f"SELF {name}={value} while acquiring: accepted in {(time.monotonic()-t)*1000:.1f} ms, reads {getattr(nm, name).value}")
        except Exception as e:
            print(f"SELF {name}={value} while acquiring: refused {type(e).__name__}: {str(e)[:120]}")
    while (b := ia.try_fetch(timeout=.2)) is not None: b.queue()
    b = shot(); print(f"SELF lag change over the mode change ms={None if b is None else round((b-a)*1000,3)}")
    try:
        print("SELF TriggerSource symbolics", nm.TriggerSource.symbolics)
    except Exception as e: print("SELF", e)
finally:
    fake.stop()
    import os; os._exit(0)
