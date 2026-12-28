"""Three calls of the original scale script. Keep its historical pass fixture valid after certification changed."""
from concurrent.futures import ThreadPoolExecutor
from itertools import count

from . import bench_scale_2026_12_28 as bench


def series(name, fn, limit=2, setup=None):
    bench.restart()
    samples = []
    for i in range(3):
        if setup:
            setup()
        elapsed, _ = bench.timed(lambda: fn(i))
        samples.append(elapsed)
    bench.LOAD = bench.os.getloadavg()[0]
    print("calls", samples, flush=True)
    bench.show(name, samples, limit)


def seed(*args):
    # The test's fake stored evaluation must now name the test split.
    from backend.api.v2 import designation
    criterion = designation.model_criterion

    def current(project, state, model, facts):
        if facts == dict(defects=100, missed=0):
            facts = dict(facts, split="test")
        return criterion(project, state, model, facts)

    with bench.patch.object(designation, "model_criterion", current):
        original(*args)


def returned():
    # The original asserts the slow path ran. Require the opposite and time a real designation too.
    from backend.api.v2 import field_evidence, store
    from backend.tests.test_crosscheck_verdict import DESIGNATED
    from backend.tests.test_operating_model import _designate
    line = bench.line
    people = iter(i for i in range(bench.N-1, 0, -1) if i % 50 == 1)
    ids = count(20000)

    designations = []

    def change():
        with store.transaction(line.project) as state:
            state["designationHistory"].append(dict(DESIGNATED, modelId="old"))
            state["activeModelId"] = "old"
        elapsed, result = bench.timed(lambda: _designate(line.api, line.pid, "model", expected="old"))
        designations.append(elapsed)
        assert result.status_code == 200, result.text

    def person(i):
        line.decide(dict(decisionId=f"d{next(people):09d}"), "NG").raise_for_status()

    def photo(i):
        bench.send(next(ids))

    with bench.patch.object(field_evidence, "_count_again", side_effect=AssertionError("full recount")):
        series("R259b-human", person, 2, change)
        series("R259b-line", photo, 1, change)
        simultaneous = []
        with ThreadPoolExecutor(2) as pool:
            for i in range(3):
                change()
                other = pool.submit(bench.timed, lambda: photo(i))
                person(i)
                simultaneous.append(other.result()[0])
        bench.LOAD = bench.os.getloadavg()[0]
        print("designation and concurrent", designations, simultaneous, flush=True)
        bench.show("designation", designations, 2)
        bench.show("concurrent", simultaneous, 1)


if __name__ == "__main__":
    bench.returned = returned
    original = bench.seed
    bench.seed = seed
    bench.series = series
    bench.main()
