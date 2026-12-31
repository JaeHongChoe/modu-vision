"""Two rules that a new place could break without any case noticing: who reads a judged photo, and who removes a copy."""
import ast
from pathlib import Path
import re

import pytest

BACKEND = Path(__file__).resolve().parents[1]

# Every place that builds the path of a numbered photo of an inspection, and why it may. A picture, a copy, a report or an
# explanation gets the bytes from ``image_cache.judged_bytes``. A new place belongs there, or here with its reason.
READS = {
    "api/v2/image_cache.py": {
        "judged": "compares the digest and hands no bytes out",
        "refusals": "says what the one hand would say, and hands no bytes out", "judged_bytes": "THE ONE HAND"},
    "api/v2/explanations.py": {
        "_judged": "looks at kind and size, then asks the one hand",
        "_inspection_source": "asks whether the file is a photo that opens (stored_issue)"},
    "api/v2/report_tables.py": {"judged_thumb": "looks for a link, then asks the one hand"},
    "api/v2/photo_tiles.py": {"display_item": "asks whether the file is a photo that opens (stored_issue)"},
    "api/v2/inspection_counts.py": {"*": "asks whether the file is a photo that opens (stored_issue)"},
    "api/v2/inspection_evidence.py": {"*": "asks whether the file is a photo that opens (stored_issue)"},
    "api/v2/inspection.py": {
        "copy_watch_results": "is there a file: the bytes come from the one hand",
        "sorted_copy": "is there a file, and the name of the original for the list of copies",
        "_stage_photos": "puts the photos there: nothing is judged yet",
        "_receive_folder": "puts the photos there: nothing is judged yet"},
    "api/v2/watch.py": {
        "secured_bytes": "the photo before it is judged, compared with the digest it was secured with",
        "_stands": "compares a digest", "_pending_twin": "compares a digest", "_free_photo": "is the number taken",
        "_admit": "writes the photo: nothing is judged yet"},
    "api/v2/carried.py": {
        "_by_bytes": "is the file the picture a word was about: compares with the digest of the record",
        "_readable_again": "the same", "displace": "the same"},
    "api/v2/decision_records.py": {
        "derive": "is there a file: the bytes come from the one hand", "*": "counts files that are there"},
    "api/v2/record_recovery.py": {"picture_of": "the identity of a picture whose record was lost, by the digest of the record"},
    "api/v2/restored_passes.py": {"link_photos": "is there a file"},
    "api/v2/evaluation_newness.py": {"*": "the identity of a picture, by the digest of the record"},
    "api/v2/preview_repair.py": {"*": "the size of a picture, by the digest of the record"},
    "api/v2/live_copies.py": {
        "_digests": "compares digests to find a copy again", "*": "the name of the original for the list of copies"},
    "api/v2/pass_stops.py": {"_rejected": "the identity of a picture for a record of an earlier version"},
    "api/v2/field_learning.py": {"freeze_holdout": "a folder of its own for bytes that were compared"},
    "api/v2/import_files.py": {"*": "numbered files of an import, not of an inspection"},
    "api/v2/label_exchange.py": {"*": "numbered files of an import of labels, not of an inspection"},
    "assistant/subscription/subscription_launch.py": {"launch": "folders of a program, not photos"},
    "engine/flow_preflight.py": {"resolve_model": "the folder of a model"},
    "engine/project_archive.py": {"_create_archive": "takes every file as it is, with the records of the same moment"},
    "upgrade_return.py": {"_receipts": "the folder of an inspection"},
    "assistant/decision_preview.py": {"*": "compares with the digest of the card, reads the size and hands nothing out"},
    "compare_readings.py": {"*": "a tool for the maintainer, on a copy of the data: it reads what is there now"},
    "upgrade_comparison.py": {"*": "a tool for the maintainer: it compares what is there now under two versions"},
}
NUMBERED = re.compile(r"/ ?str\(")


def places(text):
    """``{function: lines}`` that build a path from a number."""
    found = {}
    tree = ast.parse(text)
    functions = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef)]
    for node in ast.walk(tree):
        if not (isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div) and isinstance(node.right, ast.Call)
                and isinstance(node.right.func, ast.Name) and node.right.func.id == "str"):
            continue
        inside = [one for one in functions if one.lineno <= node.lineno <= one.end_lineno]
        name = max(inside, key=lambda one: one.lineno).name if inside else ""
        found.setdefault(name, []).append(ast.unparse(node))
    return found


def unlisted(module, text):
    allowed = READS.get(module, {})
    return {name: lines for name, lines in places(text).items() if name not in allowed and "*" not in allowed}


def test_nobody_reads_a_judged_photo_by_its_path():
    new = {}
    for path in sorted(BACKEND.rglob("*.py")):
        module = path.relative_to(BACKEND).as_posix()
        if module.startswith("tests/") or not NUMBERED.search(text := path.read_text(encoding="utf-8")):
            continue
        if found := unlisted(module, text):
            new[module] = found
        found = places(text)
        assert not {name for name in READS.get(module, {}) if name != "*" and name not in found}, f"{module}: out of the list"
    assert new == {}, "take the bytes from image_cache.judged_bytes, or say in READS why not"


def test_the_guard_sees_a_place_that_reads_by_path():
    text = "def picture(root, pid):\n    return (root / str(pid)).read_bytes()\n"
    assert unlisted("api/v2/photo_pixels.py", text) == {"picture": ["root / str(pid)"]}


# Every place in the modules of the watch that removes or moves a file, and why it is no copy that goes without a proof.
REMOVES = {
    "watch.py": {
        "_let_go": "THE ONE END of a copy",
        "_admit": "a numbered file that no row names yet: the copy in the queue is untouched",
        "secured_bytes": "moves a file with other bytes aside", "_put_aside": "moves a file without a digest aside",
        "clean_spool": "the empty folder after the end"},
}
VERBS = {"unlink", "remove", "rmtree", "rmdir", "replace", "rename", "truncate"}


def removals(text):
    tree, found = ast.parse(text), set()
    functions = [node for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)]
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in VERBS:
            if node.func.attr == "replace" and not (isinstance(node.func.value, ast.Name) and node.func.value.id == "os"):
                continue   # of a text or a data class
            inside = [one for one in functions if one.lineno <= node.lineno <= one.end_lineno]
            found.add(max(inside, key=lambda one: one.lineno).name if inside else "")
    return found


@pytest.mark.parametrize("path", sorted((BACKEND / "api/v2").glob("watch*.py")), ids=lambda path: path.name)
def test_only_one_function_of_the_watch_removes_a_copy(path):
    assert removals(path.read_text(encoding="utf-8")) == set(REMOVES.get(path.name, {}))


def test_every_removal_brings_a_proof_or_leaves_the_copy():
    """``_let_go`` takes the proof itself. The two that stand for none are used where they are defined to be true."""
    text = (BACKEND / "api/v2/watch.py").read_text(encoding="utf-8")
    calls = [node for node in ast.walk(ast.parse(text)) if isinstance(node, ast.Call)
             and isinstance(node.func, ast.Name) and node.func.id == "_let_go"]
    assert len(calls) >= 8 and all(3 <= len(call.args) <= 4 and not call.keywords for call in calls)
    given = [ast.unparse(call.args[3]) for call in calls if len(call.args) == 4]
    assert all("proof" in word or "_proven(" in word or "_taken(" in word or word == "DERIVED" for word in given), given


def test_the_guard_sees_a_copy_that_is_removed_elsewhere():
    assert removals("def tidy(root, name):\n    (root / name).unlink(missing_ok=True)\n") == {"tidy"}
