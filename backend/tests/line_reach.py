"""Which registered handlers reach the code of the line (T2 of docs/rebuild/design-release-locks-2026-12-23.md, 1.3).

Names are followed to the objects they stand for, so an import under another name is found too. A handler is read with
its dependencies, the functions they are wrapped around and the functions of the same module that they use."""
import dis
import importlib
import inspect
from types import CodeType, FunctionType, ModuleType

PACKAGE = "backend.api.v2."
LINE_MODULES = frozenset({*(PACKAGE + name for name in (
    "line_keys", "line_inference", "line_answers", "line_commissioning", "line_originals", "line_response")),
    "backend.line_timing"})
MARK = "line_key_id"
# What nearly every handler goes through, and why nothing of it answers a line. These two are read here and not followed.
COMMON = {
    "backend.api.v2.routes._project": "asks for the mark of a line request to say its own sentence while a start is not finished: "
                                      "only an authorized line request carries the mark, and none is authorized",
    "backend.api.v2.decision_records._schema": "makes the empty tables of every ledger, also those of the line",
}


def codes(code):
    yield code
    for constant in code.co_consts:
        if isinstance(constant, CodeType):
            yield from codes(constant)


def used(function):
    """(name, object) for what the function names: globals, closures, and what it imports while it runs."""
    names = function.__globals__
    for cell in function.__closure__ or ():
        try:
            yield "a closure", cell.cell_contents
        except ValueError:
            pass
    for code in codes(function.__code__):
        steps, module = list(dis.get_instructions(code)), None
        for at, step in enumerate(steps):
            if step.opname == "IMPORT_NAME":
                level = next(s.argval for s in reversed(steps[:at][-2:]) if isinstance(s.argval, int) and s.opname != "RESUME")
                module = importlib.import_module("." * level + step.argval, names.get("__package__")) if level \
                    else importlib.import_module(step.argval)
                yield step.argval, module
            elif step.opname == "IMPORT_FROM":
                found = getattr(module, step.argval, None)
                if found is None:
                    found = importlib.import_module(f"{module.__name__}.{step.argval}")
                yield step.argval, found
            elif step.opname in ("LOAD_GLOBAL", "LOAD_NAME") and step.argval in names:
                found = names[step.argval]
                yield step.argval, found
            elif step.argval == MARK:
                yield MARK, MARK


def reaches(*starts):
    """What of the line the functions touch: names, sorted. The line's own functions are not followed further."""
    waiting, seen, found = list(starts), set(), set()
    while waiting:
        function = waiting.pop()
        if id(function) in seen:
            continue
        seen.add(id(function))
        inner = inspect.unwrap(function)
        if inner is not function:
            waiting.append(inner)
        if not isinstance(function, FunctionType) or f"{function.__module__}.{function.__qualname__}" in COMMON:
            continue
        if function.__module__ in LINE_MODULES:
            found.add(function.__module__.rpartition(".")[2])
        for name, thing in used(function):
            if thing is MARK:
                found.add(MARK)
            elif isinstance(thing, ModuleType) and thing.__name__ in LINE_MODULES:
                found.add(thing.__name__.rpartition(".")[2])
            elif getattr(thing, "__module__", None) in LINE_MODULES:
                found.add(thing.__module__.rpartition(".")[2])
            elif isinstance(thing, FunctionType) and thing.__module__ == inner.__module__:
                waiting.append(thing)
    return sorted(found)


def registered(*apps):
    """(method, path, handler, what it reaches) for every HTTP route the applications really serve."""
    def walk(routes):
        for route in routes:
            if hasattr(route, "effective_candidates"):
                yield from walk(route.effective_candidates())
                continue
            original = getattr(route, "original_route", route)
            handler = getattr(original, "endpoint", None)
            if handler is None:
                continue
            asked, calls = [getattr(original, "dependant", None)], [handler]
            while asked:
                one = asked.pop()
                if one is not None:
                    calls += [one.call] if one.call is not None else []
                    asked += one.dependencies
            for method in getattr(original, "methods", None) or ():
                yield method, getattr(route, "path", "") or original.path, handler, reaches(*calls)
    for app in apps:
        yield from walk(app.routes)
