"""Writes the recording of a healthy life (``fixtures/life_answers.json``, read by life_replay.py), and leaves out by rule what nobody
may publish: python -m backend.tests.life_recording <folder of the recorded life> <folder of the server>.

Two things are left out, at any depth, also inside an answer that is kept as text:
- what a field with the name of a secret says (``SECRET``), however short it is. The words in ``AGREED``, yes or no, and a number below
  2 to the 32nd, which is a count or a limit, may stand;
- what looks made (``made``) in every other field, unless the field is in ``KNOWN``, which says why it may stand. In a page, a file
  name, an address or a key such a value may stand only where a field of ``KNOWN`` in the same recording has it too."""
import csv
import hashlib
import io
import json
from pathlib import Path
import re
import sys

LEFT_OUT = "left out"
AGREED = {LEFT_OUT, "missing"}   # "missing": that no key is stored
SECRET = re.compile("secret|signing|password|passwd|token|key|hmac|credential|authorization|cookie|비밀번호", re.I)
IDENTIFIER = "the number of a record of the synthetic life"
DIGEST = "the digest of a file, of settings or of an answer"
ADDRESS = "a public address, of a licence or of weights"
KNOWN = {
    **dict.fromkeys("activeModelId currentModelId decisionId folderId id inputReference jobId latestModelId losingAccess modelId photoId photoIds "
                    "previewId previousModelId reviewRunId run runId sourceRun targetId userId".split(), IDENTIFIER),
    **dict.fromkeys("approvalRevision archiveSha256 bodies digest etag evidenceHash inputMarks installedRevision lastArchiveSha256 manifestDigest modelFingerprint orderRevision "
                    "outputMarks ownOutputMark passCriterionRevision photoContent photoHash photoSet photoVersion pixels policyRevision policyVersion region "
                    "releaseRevision revision runningRevision settingsRevision sha256 splitDigest".split(), DIGEST),
    **dict.fromkeys(("archive", "lastArchive"), "the file name of a backup: its time, the version and eight characters"),
    **dict.fromkeys(("licenceUrl", "source"), ADDRESS),
}
RUN = re.compile(r"[A-Za-z0-9+/_=-]{32,}")
PAIR = re.compile(r"(?i)([\w-]*(?:secret|signing|password|passwd|token|hmac|credential|authorization|cookie)[\w-]*[\"']?\s*[:=]\s*[\"']?)([^\s\"'<>,;&]+)")


def made(text):
    """The parts of a text that look made: 32 characters or more of hex, of letters with digits, or of letters of both cases with
    digits and the signs of base64."""
    found = [one for one in re.findall(r"[A-Za-z0-9]{32,}", text) if re.search("[0-9]", one) and re.search("[A-Za-z]", one) or re.fullmatch("[0-9]{32,}", one)]
    for run in RUN.findall(text):
        if all(re.search(kind, run) for kind in ("[a-z]", "[A-Z]", "[0-9]")):
            found += [run]
    for one in re.findall("[0-9a-f]{32,}", text):   # the identifier in "model_<hex>"
        found += [one]
    return {*found}


def opened(text):
    """(the values in a text, how they become a text again), or nothing where it has no fields. An answer can be a table or a list of
    lines, and a value of an answer can be such a text once more."""
    body, mark = text.lstrip("\ufeff"), "\ufeff" if text.startswith("\ufeff") else ""
    if body.strip()[:1] not in ("{", "["):
        head = body.partition("\n")[0]
        if "\n" in body and "," in head and not head.lstrip().startswith("<"):
            rows = list(csv.reader(io.StringIO(body)))
            if len({*map(len, rows)}) == 1:
                def table(values):
                    out = io.StringIO()
                    csv.writer(out).writerows([rows[0], *([one[name] for name in range(len(rows[0]))] for one in values)])
                    return mark + out.getvalue()
                return [_Row((i, (rows[0][i], cell)) for i, cell in enumerate(row)) for row in rows[1:]], table
        return None
    dump = lambda value: json.dumps(value, ensure_ascii=False, separators=(",", ":"))   # noqa: E731
    try:
        return json.loads(body), lambda value: mark + dump(value)
    except ValueError:
        pass
    try:
        return [json.loads(line) for line in body.splitlines() if line], lambda values: mark + "".join(dump(one) + "\n" for one in values)
    except ValueError:
        return None


class _Row(dict):
    """A row of a table: {place: (name of the column, cell)}. Two columns can have one name."""


def below(name, key):
    """The field that a value stands for. A key that is an identifier, a folder or an address is no name of a field."""
    return name if made(key) or name in ("inputMarks", "outputMarks") else "" if "/" in key else key


def each(value, name="", known=None):
    """``value`` without what is to be left out. ``known``: what fields of ``KNOWN`` say. Without it, a set of those is collected."""
    if isinstance(value, _Row):
        return _Row((place, each(cell, column, known)) for place, (column, cell) in value.items())
    if isinstance(value, dict):
        return {cut(key, known): each(one, below(name, key), known) for key, one in value.items()}
    if isinstance(value, list):
        return [each(one, name, known) for one in value]
    if SECRET.search(name) and isinstance(value, (str, int, float)):
        return value if value in AGREED or value == "" or not isinstance(value, str) and value < 2 ** 32 else LEFT_OUT
    if not isinstance(value, str):
        return value
    if (inner := opened(value)) and isinstance(inner[0], (dict, list)):
        new = each(inner[0], name, known)
        return value if new == _plain(inner[0]) else inner[1](new)
    return value if name in KNOWN else cut(PAIR.sub(lambda found: found[0] if found[2] in AGREED else found[1] + LEFT_OUT, value), known)


def _plain(value):
    return [_plain(one) for one in value] if isinstance(value, list) else _Row((place, cell) for place, (_, cell) in value.items()) if isinstance(value, _Row) else value


def cut(text, known):
    for one in sorted(made(text) if known is not None else (), key=len, reverse=True):
        parts = re.findall("[0-9a-f]{32,}", one)
        if one not in known and not (parts and {*parts} <= known and not made(re.sub("[0-9a-f]{32,}", "", one))):
            text = text.replace(one, LEFT_OUT)
    return text


def told(value, name=""):
    """What looks made in the fields of ``KNOWN``."""
    if isinstance(value, _Row):
        return set().union(*(told(cell, column) for column, cell in value.values()))
    if isinstance(value, dict):
        return set().union(*(told(one, below(name, key)) for key, one in value.items()))
    if isinstance(value, list):
        return set().union(*(told(one, name) for one in value))
    if not isinstance(value, str) or SECRET.search(name):
        return set()
    if inner := opened(value):
        return told(inner[0], name)
    return made(value) if name in KNOWN else set()


def cleaned(recording):
    texts = recording["texts"]
    known = set().union(*(told([text]) for text in texts.values()))
    return dict(recording, texts={number: each([text], "", known)[0] for number, text in texts.items()},
                runs=[each(run, "", known) for run in recording["runs"]])


def write(recording, out):
    """The only way into the file. One text on a line, so that a person and a scan can read it."""
    recording = cleaned(recording)
    line = lambda one: json.dumps(one, ensure_ascii=False, separators=(",", ":"))   # noqa: E731
    text = ('{"zone":' + line(recording["zone"]) + ',\n"texts":{\n' + ",\n".join(line(k) + ":" + line(v) for k, v in recording["texts"].items())
            + '\n},\n"runs":[\n' + ",\n".join(map(line, recording["runs"])) + "\n]}\n")
    assert json.loads(text) == recording
    Path(out).write_text(text, encoding="utf-8")


def read(folder, server):
    """The recording from the folder in which a life wrote every call (rec/*.json, rec/blobs). ``server``: the folder of the machine that
    it ran on, which nobody else has to know. Pictures and zip files are not kept."""
    folder, texts, numbers, first = Path(folder) / "rec", {}, {}, {}
    runs = [json.loads(one.read_text(encoding="utf-8")) for one in sorted(folder.glob("*.json"))]
    journey = runs[0]["base"]
    play = journey.rsplit("/", 1)[0]
    line_files = {sha: hashlib.sha256(("sha:" + sha[:20]).encode()).hexdigest() for run in runs for which in ("at_start", "at_end")
                  for name, sha in run[which].items() if name.startswith("line/")}

    def of_any_machine(url, blob):
        """What only the machine of the recording says: its processors, its graphics cards and that nobody planned a backup there."""
        if url == "/api/v2/server/gpus":
            return first.setdefault(url, blob)
        if url.endswith("/acceleration"):
            return re.sub(rb'("cores":) ?\d+', rb"\1 8", blob)
        return re.sub(rb'("backupScheduleOff":) ?true', rb"\1 false", blob) if url.endswith("/operations-status") else blob

    def keep(sha, url=""):
        blob = of_any_machine(url, (folder / "blobs" / sha).read_bytes())
        if blob[:2] == b"PK" or not blob and sha != hashlib.sha256(b"").hexdigest():
            return None
        try:
            text = blob.decode("utf-8")
        except UnicodeDecodeError:
            return None
        text = text.replace(journey, "/life").replace(play, "/play")
        text = re.sub(re.escape(server.rstrip("/")) + r"/[^\"'\s,\\]*?/(?=[^/\"'\s,\\]*[\"'\s,\\])", "/server/", text)
        text = re.sub(r"[0-9a-f]{64}", lambda found: line_files.get(found[0], found[0]), text)
        text = re.sub(r"\b\d+\.\d+\.\d+\.\d+\b", lambda found: found[0] if found[0] in ("127.0.0.1", "0.0.0.0") else "10.221.18.2", text)
        if text not in numbers:
            numbers[text] = str(len(numbers))
            texts[numbers[text]] = text
        return numbers[text]

    def files(run, which):
        found = {}
        for name, sha in run[which].items():
            if name.startswith("line/"):
                found[name] = "sha:" + sha[:20]
            elif re.fullmatch(r"(acts|received|copy|base|rejected|operator-move|last|sheet|reported|inspected.*|sample.*|report-.*|.*\.notices|.*\.received)", name):
                found[name] = keep(sha)
        return found

    kept = []
    for run in runs:
        if run["action"] in ("look", "dump", "plain"):
            continue
        gets = {}
        for method, url, _, _, status, sha, headers in run["calls"]:
            if (one := keep(sha, url)) is not None:
                head = {k.lower(): v for k, v in headers.items() if k.lower() == "etag" and "/projects/" in url and url.count("/") == 4}
                gets.setdefault(f"{method} {url}", []).append([status, one, head])
        kept.append(dict(step=run["step"], action=run["action"], args=run["args"], ended=run["ended"], gets={k: v if len(v) == 1 else [v[0], v[-1]] for k, v in gets.items()},
                         queues=[keep(one) for one in run["queues"]], start=files(run, "at_start"), end=files(run, "at_end")))
    return dict(zone=runs[0]["zone"], texts=texts, runs=kept)


if __name__ == "__main__":
    write(read(*sys.argv[1:3]), Path(__file__).parent / "fixtures/life_answers.json")
