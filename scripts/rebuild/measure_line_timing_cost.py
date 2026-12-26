"""What noting a line request costs the request itself (backend/line_timing.py).

  python scripts/rebuild/measure_line_timing_cost.py [--calls 10000] [--pause 0.003] [--out FILE]

Each call does what one line request does around its inference: arrival, key admitted, request key looked up, a stub
evaluation in the inference slot, answer sent. Observed and plain calls alternate, so both meet the same load, and the
observed ones go to the real recorder, whose thread writes them to a file in a temporary folder at the same time.
The added time of an observed call is its time minus that of the plain call just before it. ``--pause`` seconds
lie between pairs; a second pass without a pause is the worst case for the shared interpreter lock.

No server, network, photo or model takes part: this is the cost of the notes alone, not a response time.
"""
import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace

sys.path[:0] = [str(Path(__file__).resolve().parents[2])]

from backend import line_timing  # noqa: E402

RESULT = dict(verdict="재검", modelVerdict="REVIEW", policyVersion="v", reasons=["low_confidence"])
# As long as a usual answer: the writer reads it as well.
BODY = json.dumps(dict(RESULT, decisionId="0" * 32, regions=[dict(x=1.5, y=2.5, width=30.25, height=40.5, score=.5)] * 12)).encode()


def evaluate(request):
    return RESULT


def reserve(key):
    return None


def record(project, item):
    return None


observed_evaluate, observed_reserve = line_timing.holds_slot(evaluate), line_timing.finds_stored(reserve)
observed_record = line_timing.settles(record)


async def sink(message):
    pass


async def call(folder, observed):
    request = SimpleNamespace(state=SimpleNamespace(line_received_at=time.time()), query_params={"timeoutSeconds": "5"})
    begin = time.perf_counter()
    send = line_timing.observe(request, sink, folder, "p") if observed else sink
    if observed:
        line_timing.admit(request, 200, "k")
    (observed_reserve if observed else reserve)("key")
    (observed_record if observed else record)("p", (observed_evaluate if observed else evaluate)(request))
    await send(dict(type="http.response.start", status=200))
    await send(dict(type="http.response.body", body=BODY))
    if observed:
        line_timing.ended(vars(request.state), folder, "p")
    return 1000 * (time.perf_counter() - begin)


async def run(folder, calls, pause):
    for observed in (False, True) * 50:  # what the first calls load is not what a request costs
        await call(folder, observed)
    plain, noted = [], []
    for _ in range(calls):
        plain.append(await call(folder, False))
        noted.append(await call(folder, True))
        if pause:
            time.sleep(pause)
    return plain, noted


def facts(values):
    rank = lambda share: line_timing.nearest_rank(values, share)
    return dict(median=rank(.5), p99=rank(.99), p999=rank(.999), max=max(values),
                over1ms=sum(value > 1 for value in values))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--calls", type=int, default=10_000, help="observed calls in each pass")
    parser.add_argument("--pause", type=float, default=.003, help="seconds between pairs in the first pass")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    out = dict(calls=args.calls, pause=args.pause, load=os.getloadavg() if hasattr(os, "getloadavg") else None, passes={})
    print("| 간격 | 호출 | 구분 | 중앙값 ms | p99 ms | p99.9 ms | 최대 ms | 1 ms 초과 |\n|---|---:|---|---:|---:|---:|---:|---:|")
    for name, pause in (("paced", args.pause), ("tight", 0)):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work) / "projects"
            line_timing.start(folder)  # as the server does: from here on the thread writes beside the calls
            plain, noted = asyncio.run(run(folder, args.calls, pause))
            if not line_timing.RECORDER.flush(60):
                raise SystemExit("the notes were not written")
            kept = line_timing.read(folder, "p", 0, time.time())
            # Every call is noted, or the time it came in is marked: a cost measured on dropped notes would be no cost.
            dropped = args.calls + 50 - len(kept["rows"])
            if dropped and not any(gap["reason"] == "unwritten" for gap in kept["incomplete"]):
                raise SystemExit(f"{dropped} of {args.calls + 50} neither noted nor marked")
            for store in line_timing.RECORDER._stores.values():
                store.close()
            line_timing.RECORDER._stores.clear()
        result = dict(plain=facts(plain), observed=facts(noted), dropped=dropped,
                      added=facts([b - a for a, b in zip(plain, noted)]))
        out["passes"][name] = result
        for kind in ("plain", "observed", "added"):
            row = result[kind]
            print(f"| {name} | {args.calls} | {kind} | {row['median']:.3f} | {row['p99']:.3f} | {row['p999']:.3f} | "
                  f"{row['max']:.3f} | {row['over1ms']} |")
        print(f"\n{name}: dropped and marked {dropped}\n")
    if args.out:
        args.out.write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
