"""The answers that a save keeps, and the file beside an input record, outlive the code that made them.

``input_answers.FORM`` and ``input_index.FORM`` say which code that was. When a function they rest on begins to mean
something else, the number has to be raised, or a project goes on with answers of the earlier meaning. This test makes that
impossible to forget: it follows the calls from the functions that make the answers through the source, and holds one digest
for each function, class and constant it comes to. Comments and docstrings count too: whoever changes them only writes the
new digest here.
"""
import ast
import hashlib
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
PACKAGE = "api/v2/"   # Its modules go by their own name here, the others by their path.

# What is written into the file beside the record, and what is kept in the catalogue (it reads that file as well).
FILE = ("input_index._made", "input_index._written")
ANSWERS = ("input_answers._Answers", "input_answers.compare", "input_answers.joining", "input_answers.edits",
           "input_answers.sums", "input_answers.regrouped", "input_answers.parted", "input_answers.SCHEMA",
           "splits.part_groups")

# The modules whose functions are followed, and single names of others.
FOLLOWED = {"duplicate_labels", "engine/class_semantics", "evidence_units", "input_answers", "input_index",
            "inspection_region", "label_names", "label_requests", "missed_evidence", "model_manifests", "region_geometry", "splits", "store", "verdict"}
ALSO = {"./team_upgrade_precheck.implicit_goodbad", "model_description.catalogue_labels", "photo_pages.PIXELS",
        "stored_results.SUPPORTED", "verdicts.two_people"}

# Not followed, and why no kept answer changes its meaning with them.
ASIDE = {
    **dict.fromkeys(("input_answers.FORM", "input_index.FORM", "input_index.NAME"), "the numbers themselves"),
    **dict.fromkeys(("missed_evidence._outside", "missed_evidence._measured", "missed_evidence._covers",
                     "missed_evidence._good_names", "missed_evidence._rows", "missed_evidence.scan"),
                    "results that are not in the record of misses yet: an answer rests on the stored rows only"),
    **dict.fromkeys(("missed_evidence.name_it", "missed_evidence._keep_original"), "a line in the log, a copy of a file"),
    **dict.fromkeys(("photo_pages.connection", "photo_pages.metadata", "photo_pages.records", "read_form.active",
                     "approval_revision.previewing", "photo_rows.Photos"), "how stored rows are read, not what they say"),
    "errors.ApiV2Error": "how a refusal is told",
}


FUNCTION = ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda
FOR_EACH = ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp


def bound(node):
    """The names that a function or a comprehension gives a value itself: they hide what the module calls the same."""
    if isinstance(node, FOR_EACH):
        found, waiting = set(), [part.target for part in node.generators]
    else:
        found = {part.arg for part in ast.walk(node.args) if isinstance(part, ast.arg)}
        waiting = list(node.body) if isinstance(node.body, list) else [node.body]
    while waiting:
        part = waiting.pop()
        if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Store):
            found.add(part.id)
        if not isinstance(part, (*FUNCTION, *FOR_EACH, ast.ClassDef)):
            waiting.extend(ast.iter_child_nodes(part))
    return found


def mentioned(node, hidden=frozenset()):
    """Every name in ``node`` that is not one of its own, and every ``module.name``."""
    if isinstance(node, (*FUNCTION, *FOR_EACH)):
        hidden = hidden | bound(node)
    if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id not in hidden:
        yield node.value.id, node.attr
    elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load) and node.id not in hidden:
        yield node.id, None
    for part in ast.iter_child_nodes(node):
        yield from mentioned(part, hidden)


class Source:
    def __init__(self, changed):
        self.changed, self.modules = changed, {}

    def module(self, name):
        """``({name: [(node, source)]}, {imported name: (module, name in it or None)})``"""
        if name not in self.modules:
            path = BACKEND / f"{name if '/' in name else PACKAGE + name}.py"
            if not path.is_file():
                path = path.with_suffix("") / "__init__.py"
            text = self.changed.get(name) or path.read_text(encoding="utf-8")
            tree, lines = ast.parse(text), text.splitlines()
            own, brought = {}, {}
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    named = [node.name]
                elif isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                    named = [part.id for part in ast.walk(node) if isinstance(part, ast.Name) and isinstance(part.ctx, ast.Store)]
                else:
                    continue
                first = min([node.lineno, *(mark.lineno for mark in getattr(node, "decorator_list", ()))])
                for word in named:
                    own.setdefault(word, []).append((node, "\n".join(lines[first - 1:node.end_lineno])))
            here = path.relative_to(BACKEND).parent.parts
            for node in ast.walk(tree):
                if not isinstance(node, ast.ImportFrom) or not node.level and (node.module or "").split(".")[0] != "backend":
                    continue
                where = [*(here[:len(here) - node.level + 1] if node.level else ()),
                         *(node.module or "").split(".")[0 if node.level else 1:]]
                where = "/".join(part for part in where if part)
                for item in node.names:
                    inner = f"{where}/{item.name}"
                    a_module = (BACKEND / f"{inner}.py").is_file()
                    target = inner if a_module else where
                    target = target.removeprefix(PACKAGE) if "/" in target else f"./{target}"
                    brought[item.asname or item.name] = target, None if a_module else item.name
            self.modules[name] = own, brought
        return self.modules[name]

    def digest(self, name):
        module, _, own = name.rpartition(".")
        return hashlib.sha256("\n".join(text for _, text in self.module(module)[0][own]).encode()).hexdigest()[:12]

    def called(self, name):
        """Every name of the backend that this one mentions."""
        module, _, own = name.rpartition(".")
        names, brought = self.module(module)
        for node, _ in names[own]:
            for word, attribute in mentioned(node):
                if attribute is None and word in names:
                    yield f"{module}.{word}"
                elif word in brought:
                    where, what = brought[word]
                    if (what is None) == (attribute is not None) and (what or attribute) in self.module(where)[0]:
                        yield f"{where}.{what or attribute}"

    def follow(self, roots):
        """``(names that the roots rest on, names of other modules that nobody has decided about)``."""
        found, unknown, waiting = set(), {}, list(roots)
        while waiting:
            name = waiting.pop()
            if name in found:
                continue
            found.add(name)
            for other in self.called(name):
                if other in ASIDE:
                    continue
                if other.rpartition(".")[0] in FOLLOWED or other in ALSO:
                    waiting.append(other)
                else:
                    unknown[other] = name
        return found, unknown


def found_in(changed):
    source = Source(changed)
    file, odd = source.follow(FILE)
    answers, others = source.follow(ANSWERS)
    return source, file, answers | file, {**odd, **others}


def complaints(changed):
    source, file, names, unknown = found_in(changed)
    said = [f"{other} is called by {name}: a kept answer may rest on it. Add it to ALSO, or to ASIDE with the reason."
            for other, name in sorted(unknown.items())]
    for name in sorted(names | DIGESTS.keys()):
        now = source.digest(name) if name in names else None
        if now != DIGESTS.get(name):
            raised = "input_index.FORM and input_answers.FORM" if name in file else "input_answers.FORM"
            line = f'write "{name}": "{now}" into DIGESTS' if now else f'take "{name}" out of DIGESTS'
            said.append(f"{name} is not what it was. The meaning changed: raise {raised}, and {line}. "
                        f"Only the wording changed: {line}.")
    return said


def test_a_function_that_kept_answers_rest_on_does_not_change_unnoticed():
    said = complaints({})
    assert not said, "\n" + "\n".join(said)


def test_a_changed_function_is_named_with_the_number_to_raise():
    changes = {"model_manifests._same_marks": "input_answers.FORM", "verdicts.two_people": "input_answers.FORM",
               "evidence_units.token": "input_index.FORM and input_answers.FORM"}
    changed = {}
    for name in changes:
        module, _, own = name.rpartition(".")
        text = (BACKEND / f"{PACKAGE}{module}.py").read_text(encoding="utf-8")
        assert text.count(f"\ndef {own}(") == 1
        changed[module] = text.replace(f"\ndef {own}(", f"\n@changed\ndef {own}(")
    before = complaints({})
    said = [line for line in complaints(changed) if line not in before]
    assert len(said) == len(changes), said
    for name, number in changes.items():
        assert any(line.startswith(name + " ") and f"raise {number}, and" in line for line in said), said


DIGESTS = {
    "./team_upgrade_precheck.implicit_goodbad": "a9420cda4719",
    "duplicate_labels.UPRIGHT": "d15e074a6c79",
    "duplicate_labels.picture": "20d4a123c5b9",
    "engine/class_semantics.CLASS_ROLES": "28d5122aee64",
    "engine/class_semantics.ROLE_DEFECT": "c7c2e3e271a7",
    "engine/class_semantics.ROLE_NORMAL": "12bc692944a4",
    "engine/class_semantics.ROLE_UNKNOWN": "ab35e14dd3de",
    "engine/class_semantics._DEFECT_TOKENS": "99dd1134ba3b",
    "engine/class_semantics._NEGATIONS": "61b07fae2905",
    "engine/class_semantics._NORMAL_NAMES": "5df89424803b",
    "engine/class_semantics._NORMAL_TOKENS": "1c6c0ad46c8e",
    "engine/class_semantics.class_name_tokens": "a8e861fe8233",
    "engine/class_semantics.class_role": "2a2daf3ee941",
    "engine/class_semantics.resolve_class_role": "198f376ad8ef",
    "evidence_units.Around": "c6b018867b8a",
    "evidence_units.KEY": "dcc3095f5d9f",
    "evidence_units.LINKS": "643484723365",
    "evidence_units.NAMED": "26d96e3d4434",
    "evidence_units.ODD": "2209efdf17c8",
    "evidence_units.REACH": "3d2ce9ccc6bb",
    "evidence_units.Trained": "57bc8ae562d2",
    "evidence_units._Links": "7e9232986a58",
    "evidence_units._Part": "ea3dc1a27b5f",
    "evidence_units._among": "6b4a38b6e5d8",
    "evidence_units._called_defects": "022ec3d3f556",
    "evidence_units._defect": "4f1f254f8a9a",
    "evidence_units._entries": "d132944dad40",
    "evidence_units._good": "05ba4a96b6ed",
    "evidence_units._grouped": "f36f9eb7f85c",
    "evidence_units._left": "be0b8334a146",
    "evidence_units._live": "a24f8165cabb",
    "evidence_units._named": "0967af934bcf",
    "evidence_units._names": "adc8c3074b8e",
    "evidence_units._reached": "ac0eae5e056d",
    "evidence_units._tokens": "a2537603144f",
    "evidence_units.compare": "1ed9dd2aa8d8",
    "evidence_units.follow": "69fabdd26037",
    "evidence_units.handed_down": "cb7eaa6e1907",
    "evidence_units.packed": "14fe39769ca5",
    "evidence_units.token": "7b6fec65e693",
    "evidence_units.tokens": "61b524c643bc",
    "evidence_units.unsettled": "3e5eff830b7f",
    "input_answers.BASE": "4b54a7edbcce",
    "input_answers.CHANGED": "2184a31c57e6",
    "input_answers.EDITS": "7662b435c7e6",
    "input_answers.LISTS": "461601473eb9",
    "input_answers.NO_MISSES": "3810a163a0b1",
    "input_answers.PARTS": "884035231c84",
    "input_answers.PROOF": "f3e2bef67def",
    "input_answers.Rows": "ace9b39c08d4",
    "input_answers.SCHEMA": "184ad0af7a43",
    "input_answers.SUMS": "e8bda07396a4",
    "input_answers.WRONG": "f470970b0bf2",
    "input_answers._Answers": "b524542eeee6",
    "input_answers._FIRST": "0efa59b4b49f",
    "input_answers._OPEN": "3915f6a9547e",
    "input_answers._There": "7c22ed0ac334",
    "input_answers._adds": "3d5f6053eb0d",
    "input_answers._changes": "03abee229a43",
    "input_answers._commit": "2f439e931b9e",
    "input_answers._corrected": "ca834fff14f6",
    "input_answers._counter": "871002e094e5",
    "input_answers._current": "10108a7f7bf9",
    "input_answers._edits_after": "385bbcf47ff5",
    "input_answers._edits_of_all": "5d385f206173",
    "input_answers._keep": "d3f6773be159",
    "input_answers._load": "2142351ea4b1",
    "input_answers._mark": "350fc57067c2",
    "input_answers._misses": "81b560709795",
    "input_answers._next_commit": "0f7196a5c649",
    "input_answers._photo": "6e66681a0816",
    "input_answers._photo_number": "96ddbe4feb20",
    "input_answers._photos_digests": "8387a551a2ee",
    "input_answers._proof": "8a773e0e0db0",
    "input_answers._proven": "e8268f93313c",
    "input_answers._store": "d6dc2ff09fcc",
    "input_answers._sums_after": "7084c10af3eb",
    "input_answers._tied_otherwise": "0bca320cf03d",
    "input_answers._trigger": "4dc8512c751d",
    "input_answers._upright": "4c28eb0912da",
    "input_answers.compare": "3ad6e5f344d0",
    "input_answers.edits": "50d3b3a9b0a1",
    "input_answers.forget": "8c74e515d8a6",
    "input_answers.joining": "8f156e3eeab7",
    "input_answers.kept": "15090773a399",
    "input_answers.parted": "64646628b0fd",
    "input_answers.ready": "7081acf75823",
    "input_answers.regrouped": "0a574b5a86ad",
    "input_answers.sums": "342db3265a07",
    "input_answers.tied": "9bf2e6f036f2",
    "input_index.CARRIED": "fd25bbbb2a4b",
    "input_index.COMPARED": "fd25bbbb2a4b",
    "input_index.DEFECT": "fd25bbbb2a4b",
    "input_index.Input": "cf8fe0bddb76",
    "input_index.MAGIC": "b54b5d4bc63f",
    "input_index.TEST": "fd25bbbb2a4b",
    "input_index.Unusable": "929c2100a5bc",
    "input_index._CHECKED": "b7cb2422d18c",
    "input_index._File": "0738fa3531aa",
    "input_index._Tables": "d016710f6dc7",
    "input_index._Tested": "04c52b4926a9",
    "input_index._Text": "d26e5622002f",
    "input_index._beside": "5dc21ec68faa",
    "input_index._checked": "185aa88bdfdf",
    "input_index._checked_record": "214e5c19d81c",
    "input_index._digest": "f7cf56d81a4f",
    "input_index._find": "a1ea9f52eff6",
    "input_index._lock": "36dc97c60458",
    "input_index._made": "5da42ac7f0e9",
    "input_index._make": "1b0928ef2907",
    "input_index._making": "33528abc7c26",
    "input_index._note": "db5dac81a32e",
    "input_index._opened": "33d96337c124",
    "input_index._order": "1fb703a0e0d4",
    "input_index._places": "62e39048f921",
    "input_index._store": "8dfaa818c201",
    "input_index._table": "be640332a85e",
    "input_index._written": "eda198cefa0e",
    "input_index.load": "cb73b140346f",
    "inspection_region.APPLIED": "47ab4ab4d1b8",
    "inspection_region.digest_of": "39125a756b5c",
    "label_names._history": "0458b9db0568",
    "label_names._logged": "877b5f87f881",
    "label_names._names": "9776517b345a",
    "label_names._reader": "91cc956b42e2",
    "label_names.apart": "34f9a5d7ad2c",
    "label_names.called_good": "d0185e9715db",
    "label_names.earlier_names": "7a96081ca9f7",
    "label_names.good_aliases": "ae8df2161e16",
    "label_names.history": "94900e4285fe",
    "label_names.meaning": "fc147028a300",
    "label_names.names_of": "19c95fa94db9",
    "label_names.present": "6d4ae7549f61",
    "label_names.theirs": "8b3aea223ee7",
    "label_names.unshared": "6eb4f7798bf2",
    "label_requests.LabelProposal": "c8be6000ac9c",
    "label_requests.LabelRequestView": "341b4feef128",
    "label_requests.MARKS": "a3e7befa91a2",
    "label_requests.OriginalLabel": "5ff11b46556a",
    "label_requests.RequestState": "e9a04d0514d3",
    "label_requests._exists": "2257820ea4ce",
    "label_requests._row": "a3ec47f25972",
    "label_requests.damaged": "6575da97c28b",
    "label_requests.open_requests": "0cb884d6a3c5",
    "label_requests.original_of": "c6c4ab439aa1",
    "label_requests.original_photos": "9fc760f491e3",
    "label_requests.outdated": "9a7f5df92661",
    "label_requests.photo_of": "d15ab373d6d7",
    "label_requests.request_ids": "a61cfa5a16a5",
    "label_requests.stored": "0f357d3543ee",
    "label_requests.view": "6e743e9aae96",
    "label_requests.whole": "03efa3c7fa62",
    "missed_evidence.DROPPED": "5b95a524a6a2",
    "missed_evidence.Evidence": "47cbfc8f0a34",
    "missed_evidence.FLAG": "7908288824ca",
    "missed_evidence.MIN_OVERLAP": "0a0498f32496",
    "missed_evidence.ODD": "33d893855c96",
    "missed_evidence.PICTURE_KEYS": "d39ff22e1503",
    "missed_evidence.Record": "6705b10c0b72",
    "missed_evidence.TRUTH": "18df1300470c",
    "missed_evidence._facts_of": "1c9300c7ffa1",
    "missed_evidence._masks_cover": "3678441fa875",
    "missed_evidence._overlap": "01d5292a38c5",
    "missed_evidence._painted": "85f9d9d4ab0f",
    "missed_evidence._ready": "214f3222396b",
    "missed_evidence._reason": "88dccafbf570",
    "missed_evidence._region": "1811bf67494d",
    "missed_evidence._roles": "c89da9555eaa",
    "missed_evidence.checked_marks": "1b08fc62072a",
    "missed_evidence.confirmed": "87e1001900a7",
    "missed_evidence.counted": "bb134b4a0ae6",
    "missed_evidence.flag": "b40aa54e7982",
    "missed_evidence.load": "a5ecca1ca125",
    "missed_evidence.present": "861f3046543d",
    "missed_evidence.present_name": "20f67e7a306b",
    "missed_evidence.renamed": "886c27aa8196",
    "missed_evidence.rows_of": "4b17449d5f2c",
    "missed_evidence.shows_defect": "c24e425b305d",
    "model_description.catalogue_labels": "64e746624c10",
    "model_manifests.Comparison": "20e3bfbba205",
    "model_manifests.REASONS": "7ec7e2e83ee6",
    "model_manifests.UNREAD": "aa65a9a42514",
    "model_manifests._Files": "1db15c3b476e",
    "model_manifests._compared_rows": "f4312141ade6",
    "model_manifests._fits": "04988703c41c",
    "model_manifests._good_in_force": "5ce984a43942",
    "model_manifests._good_keys": "51e056557055",
    "model_manifests._marks": "e7522381976a",
    "model_manifests._matches_baseline": "343e1929b6bd",
    "model_manifests._name": "b792462bbcbd",
    "model_manifests._names_of_marks": "57cb9af35d5b",
    "model_manifests._projection": "d7c68bbd59e9",
    "model_manifests._same_marks": "64e4d7d34739",
    "model_manifests._shapes": "8f5598af1653",
    "model_manifests._stamp": "baccd234a5eb",
    "model_manifests._training_input": "1c209876301a",
    "model_manifests.compare_inputs": "ab0d0bc05408",
    "model_manifests.compare_later": "7109984224a6",
    "model_manifests.compared_digests": "c6aa85f1d574",
    "model_manifests.criterion": "0cfe30f9332f",
    "model_manifests.digest_bytes": "bd90ed256c5c",
    "model_manifests.directory": "6e12a17172f8",
    "model_manifests.edited": "b42dac3c4e79",
    "model_manifests.encoded": "233412e1df91",
    "model_manifests.later_evaluations": "72991b6dd8ee",
    "model_manifests.measured_otherwise": "08ab2dfb1711",
    "model_manifests.names_of": "602a1f9254cb",
    "model_manifests.object_path": "fb06adaa3395",
    "model_manifests.read": "9dc59d30539f",
    "model_manifests.reevaluation_inputs": "3ae3a37a1543",
    "model_manifests.truth": "b3c0003414f4",
    "photo_pages.PIXELS": "dee3466375c9",
    "region_geometry.HANDLING": "7939a88adcb6",
    "region_geometry.MAX_POINTS": "463d6db1458c",
    "region_geometry.MAX_SHAPES": "cdc80036f278",
    "region_geometry.VERSION": "07fb8dc92537",
    "region_geometry.WHOLE_PHOTO": "5f7437edf625",
    "region_geometry._point": "e6a15472e59f",
    "region_geometry._shape": "5f1d19965280",
    "region_geometry.canonical": "5709e6a327ba",
    "region_geometry.digest": "7a36a542f84d",
    "splits.part_groups": "6a164d1d6123",
    "store.DEFAULT_MISS_RATE_TARGET": "002fec925687",
    "store.ListedProject": "c167a9f7fc78",
    "store.MAX_LABEL": "02c60d129dcf",
    "store.State": "5107bc5067f4",
    "store.all_labels": "3254951020b9",
    "store.class_folder": "9fbc729b000e",
    "store.copied": "112a23fc4218",
    "store.draw_order": "cc1375c3c7ff",
    "store.explicit_roles": "432e85b4b245",
    "store.label_key": "26347258523c",
    "store.miss_rate_target": "362b335c2dd1",
    "store.named": "301762675bf5",
    "store.normal_label": "aadb69ddc7b3",
    "store.normal_names": "6557d8100bb7",
    "store.photo_labels": "7a43d3c20ecc",
    "store.role_key": "e36f0b24a1b0",
    "store.same_label": "3ea7203afa86",
    "store.search_text": "f0a524d6e068",
    "store.v2_dir": "2f56967a002d",
    "store.without_photos": "4e05d55125f9",
    "stored_results.SUPPORTED": "d49f4313f791",
    "verdict.normal_classes": "77b96e7b4eab",
    "verdict.project_normal_classes": "63c9958868d4",
    "verdicts.two_people": "a9f5b061e1d1",
}
