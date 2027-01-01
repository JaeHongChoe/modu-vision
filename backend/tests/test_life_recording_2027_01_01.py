"""What may stand in the recording of a life (``fixtures/life_answers.json``), and that its writer leaves the rest out by rule
(docs/rebuild/customer-life-2026-12-30.md, 18.12). The names of the fields and the look of a value are written here a second time."""
import csv
import io
import json
import re
import secrets

import pytest

from backend.tests import life_recording as recording
from backend.tests.life_replay import RECORDED

NAMED = re.compile("secret|signing|password|token|key|hmac|credential|authorization|cookie", re.I)
WORDS = {"left out", "missing"}


def looks_made(value):
    return any(re.search(r"[a-z]", run) and re.search(r"[A-Z]", run) and re.search(r"\d", run) or re.search("[0-9a-fA-F]{32}", run)
               for run in re.findall(r"[A-Za-z0-9+/_=-]{32,}", value))


def said(value, name=""):
    """(the name of the field, the value) of every text in ``value``, also of an answer inside a text, of a line and of a cell."""
    if isinstance(value, dict):
        for key, one in value.items():
            yield "(a key)", key
            yield from said(one, name if looks_made(key) or name.endswith("Marks") else "" if "/" in key else key)
    elif isinstance(value, list):
        for one in value:
            yield from said(one, name)
    elif isinstance(value, str):
        body = value.lstrip("\ufeff")
        for parts in ([body], body.splitlines()):
            try:
                inner = [json.loads(one) for one in parts if one.strip()]
            except ValueError:
                continue
            if any(isinstance(one, (dict, list)) for one in inner):
                yield from said(inner, name)
                return
        if "\n" in body and "," in body.partition("\n")[0] and not body.startswith("<"):
            for row in csv.DictReader(io.StringIO(body)):
                for column, cell in row.items():
                    yield column or "", cell if isinstance(cell, str) else ""
            return
        yield name, value


def refused(texts):
    """What the recording may not hold: [(the field, why)]. No value is named."""
    every = [one for text in texts for one in said([text])]
    known = {part for name, value in every if name in recording.KNOWN for part in re.findall("[0-9a-f]{32,}", value)}
    found = []
    for name, value in every:
        if NAMED.search(name) and name != "(a key)" and len(value) > 16 and value not in WORDS:
            found.append((name, "a secret by its name"))
        elif name not in recording.KNOWN and looks_made(re.sub("[0-9a-f]{32,}", lambda part: "" if part[0] in known else part[0], value)):
            found.append((name, "looks made, and the table does not name the field"))
    return found


def test_the_recording_holds_no_secret():
    kept = json.loads(RECORDED.read_text(encoding="utf-8"))
    assert len(kept["texts"]) > 400
    assert refused([*kept["texts"].values(), json.dumps(kept["runs"])]) == []
    # Once more without reading any structure: the name of a secret, and what follows it.
    for found in re.finditer(r'(?i)(secret|signing|password|token|hmac|credential|authorization|cookie)\w*[\\"]+: ?[\\"]+([^"\\]+)', RECORDED.read_text(encoding="utf-8")):
        assert found[2] in WORDS or len(found[2]) <= 16, found[1]


def test_the_file_is_what_its_writer_writes(tmp_path):
    kept = json.loads(RECORDED.read_text(encoding="utf-8"))
    recording.write(kept, tmp_path / "again")
    assert (tmp_path / "again").read_bytes() == RECORDED.read_bytes()


def test_every_field_of_the_table_is_used_and_is_no_secret():
    kept = json.loads(RECORDED.read_text(encoding="utf-8"))
    used = {name for text in [*kept["texts"].values(), json.dumps(kept["runs"])] for name, value in said([text]) if looks_made(value)}
    assert {*recording.KNOWN} <= used, {*recording.KNOWN} - used
    assert not [name for name in recording.KNOWN if NAMED.search(name)] and all(recording.KNOWN.values())


def made_up(kind):
    return dict(hex=secrets.token_hex(32), base64=secrets.token_urlsafe(40) + "aB3", short="Pa55-w0rd")[kind]


def lined(answer):
    return json.dumps(answer) + "\n" + json.dumps(dict(id=1)) + "\n"


def table(answer):
    out = io.StringIO()
    csv.writer(out).writerows([[*answer, "photo"], [*answer.values(), "a.png"]])
    return "\ufeff" + out.getvalue()


PLACES = {
    "a field": json.dumps, "deep": lambda one: json.dumps(dict(items=[dict(settings=[one])]), indent=1), "a list": lambda one: json.dumps({k: [v, v] for k, v in one.items()}),
    "a text in an answer": lambda one: json.dumps(dict(items=[dict(body=json.dumps(dict(hook=one)))])),
    "a text in a text": lambda one: json.dumps(dict(body=json.dumps(dict(body=json.dumps(one))))), "lines": lined, "a table": table,
    "a page": lambda one: "<p>" + "".join(f"{k}={v}" for k, v in one.items()) + "</p>",
}


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("kind", ["hex", "base64", "short"])
@pytest.mark.parametrize("name", ["secret", "signingSecret", "webhook_token", "apiKey", "Authorization", "session_cookie", "adminPassword", "hmacValue", "credentials"])
def test_the_writer_leaves_out_what_the_name_of_its_field_says(tmp_path, place, kind, name):
    if (place, name) == ("a page", "apiKey") and kind == "short":
        return   # a short word after "key" in a page can be any word
    value = made_up(kind)
    kept = dict(zone="UTC", texts={"0": PLACES[place]({name: value}), "1": '{"id":"a"}'}, runs=[])
    if kind != "short":
        assert refused(kept["texts"].values())   # the test of the file sees it there
    recording.write(kept, tmp_path / "out")
    written = (tmp_path / "out").read_text(encoding="utf-8")
    assert value not in written and "left out" in written and refused(json.loads(written)["texts"].values()) == []


@pytest.mark.parametrize("place", PLACES)
@pytest.mark.parametrize("kind", ["hex", "base64"])
def test_the_writer_leaves_out_what_looks_made_in_a_field_that_nobody_named(tmp_path, place, kind):
    value = made_up(kind)
    kept = dict(zone="UTC", texts={"0": PLACES[place](dict(note=value))}, runs=[dict(args=[value], gets={"GET /a/" + value: [[200, "0", {}]]})])
    assert refused(kept["texts"].values())
    recording.write(kept, tmp_path / "out")
    written = (tmp_path / "out").read_text(encoding="utf-8")
    assert value not in written and refused(json.loads(written)["texts"].values()) == []


def test_a_secret_that_an_identifier_field_holds_too_does_not_come_back(tmp_path):
    """Known is what a field of the table says; a field with the name of a secret is never read for it, and is left out whatever it says."""
    run = secrets.token_hex(16)
    answer = dict(runId=run, url=f"/api/v2/inspections/{run}/photos", secret=run, count=3, tokens=120000, signingReady=True, passwordState="missing")
    recording.write(dict(zone="UTC", texts={"0": json.dumps(answer)}, runs=[]), tmp_path / "out")
    assert json.loads(json.loads((tmp_path / "out").read_text(encoding="utf-8"))["texts"]["0"]) == answer | dict(secret="left out")


def test_an_answer_without_a_secret_is_written_as_it_came(tmp_path):
    texts = {"0": '{ "a" : 1 }', "1": "\ufeffname,count\r\nx,1\r\n", "2": "plain words", "3": '{"a":1}\n{"b":"{\\"c\\": 2}"}\n', "4": ""}
    recording.write(dict(zone="UTC", texts=texts, runs=[]), tmp_path / "out")
    assert json.loads((tmp_path / "out").read_text(encoding="utf-8"))["texts"] == texts


def test_a_life_is_read_and_written_without_its_machine_and_its_secret(tmp_path):
    value, blobs = made_up("base64"), tmp_path / "play/rec/blobs"
    blobs.mkdir(parents=True)
    bodies = {"1": json.dumps(dict(secret=value, folder="/srv/one/work/photos/a.png", host="http://10.1.2.3:8000")).encode(), "2": b"PK\x03\x04", "3": b"base"}
    for name, body in bodies.items():
        (blobs / name).write_bytes(body)
    run = dict(base="/srv/one/play/life", zone="UTC", step="snapshot", action="save", args=["before"], ended=1., queues=["1"], at_start={"base": "3", "url": "1"},
               at_end={"line/a.png": "a" * 64}, calls=[["GET", "/api/v2/projects/p/decision-webhook", {}, None, 200, "1", {"ETag": "x"}], ["GET", "/zip", {}, None, 200, "2", {}]])
    (tmp_path / "play/rec/1.json").write_text(json.dumps(run), encoding="utf-8")
    recording.write(recording.read(tmp_path / "play", "/srv/one"), tmp_path / "out")
    written = (tmp_path / "out").read_text(encoding="utf-8")
    assert not [word for word in (value, "/srv/one", "10.1.2.3") if word in written]
    kept = json.loads(written)
    assert [*kept["runs"][0]["gets"]] == ["GET /api/v2/projects/p/decision-webhook"] and kept["runs"][0]["start"] == {"base": "1"}
    assert json.loads(kept["texts"]["0"]) == dict(secret="left out", folder="/server/a.png", host="http://10.221.18.2:8000")
