"""Temporary. Every reading of the review list and of the disagreements is made a second time by the code before
(``review_queue_before``, the list of the joint tree) and compared. A stable difference fails the test in which it happened."""
import collections
import json
import threading
import traceback

import pytest

count, inside, faults, names = collections.Counter(), threading.local(), [], []


def result(call):
    try:
        return "ok", json.loads(json.dumps(call(), default=str))
    except Exception as exc:
        return type(exc).__name__, str(exc)


def short(name, a, b):
    """Both answers from shortly before the place where they part, 300 characters each."""
    a, b = (json.dumps(x, ensure_ascii=False) for x in (a, b))
    at = max(0, next((n for n, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b))) - 80)
    return f"QUEUE-DIFFERENCE {name} at {at} of {len(a)}/{len(b)}\n  new: {a[at:at + 300]}\n  old: {b[at:at + 300]}"


def twice(name, new, old, real):
    if getattr(inside, "on", False):
        return real()
    inside.on, inside.ready = True, set()
    try:
        for _ in range(4):
            inside.ready = set()
            a = result(new)
            table = inside.ready
            b, c = result(old), result(new)
            if a == b:
                break
        count[name, "compared"] += 1
        count[name, "table ready" if table == {True} else "table not ready" if table else "table not asked"] += 1
        count[name, "answers with entries" if a[0] == "ok" and a[1] and a[1] != [[], []] else "empty or refused"] += 1
        if a != b and a == c:
            count[name, "stable difference"] += 1
            faults.append(short(name, a, b))
        elif a != b:
            count[name, "changes by itself"] += 1
    except Exception:
        count[name, "comparison failed"] += 1
        faults.append("QUEUE-DIFFERENCE comparison failed " + traceback.format_exc()[-600:])
    finally:
        inside.on = False
    return real()


def judged(item, when):
    found, faults[:] = list(faults), []
    if found:
        names.append(f"{item.nodeid} [{when}] {len(found)}")
        pytest.fail("\n".join(found[:4]), pytrace=False)


@pytest.hookimpl(wrapper=True)
def pytest_runtest_call(item):
    value = yield
    judged(item, "call")
    return value


@pytest.hookimpl(wrapper=True)
def pytest_runtest_teardown(item, nextitem):
    value = yield
    judged(item, "teardown or a test that failed by itself")
    return value


def pytest_terminal_summary(terminalreporter):
    said = {name: {what: n for (one, what), n in sorted(count.items()) if one == name} for name in ("entries", "page", "differences")}
    terminalreporter.write_line("QUEUE-TWICE " + json.dumps(said))
    for name in names:
        terminalreporter.write_line("QUEUE-TWICE-TEST " + name)


def pytest_configure(config):
    from backend.api.v2 import review_queue as now, review_queue_before as before, waiting_records
    entries, read, differences, ready = now.entries, now._read_queue, now.open_differences, waiting_records.ready

    def counted(db):
        there = ready(db)
        if hasattr(inside, "ready"):
            inside.ready.add(there)
        return there

    waiting_records.ready = counted

    def both(project, state, request, *, photos=None, catalog=None, lines=now._every, **kw):
        photos = None if photos is None else list(photos)
        rows = lambda: None if photos is None else iter(photos)  # noqa: E731
        none = lines is None or kw.get("only_inspection")
        s = lambda: state  # noqa: E731
        return twice("entries", lambda: list(entries(project, s(), request, photos=rows(), catalog=catalog,
                                                     lines=None if none else now._every, **kw)),
                     lambda: [r for r in before.entries(project, s(), request, photos=rows(), catalog=catalog, **kw)
                              if not (none and r["kind"] == "line")],
                     lambda: entries(project, state, request, photos=rows(), catalog=catalog, lines=lines, **kw))

    def queue(project, request, **kw):
        return twice("page", lambda: read(project, request, **kw), lambda: before._read_queue(project, request, **kw),
                     lambda: read(project, request, **kw))

    def differing(project, state, deleted, listed):
        def plain(f):
            found, answered = f(project, state, deleted, listed)
            return [found, sorted(map(list, answered))]
        return twice("differences", lambda: plain(differences), lambda: plain(before.open_differences),
                     lambda: differences(project, state, deleted, listed))

    now.entries, now._read_queue, now.open_differences = both, queue, differing
