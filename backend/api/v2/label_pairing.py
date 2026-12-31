"""What an export of this product says about its photos, and what an import does with it.

An export holds no photos and names them "images/<photo id>-<name>". Its ``photos.json`` (and the image records of its
COCO file) say which photo each name stands for. An import pairs the labels with the original photos through it, keeps
who drew a box when the export names that person, and restores a photo that was confirmed without a defect.

An import also meets photos the project has already. The same photo is one with the same file bytes or the same decoded
pixels, the rule of ``duplicate_labels``: never the same name. Such a photo gets the labels instead of a copy.
"""
import io
import json
import math
import os
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import PurePosixPath
from types import SimpleNamespace

from PIL import Image

from . import duplicate_labels, label_names, moves, routes, store
from .errors import ApiV2Error

MANIFEST = "photos.json"
TOLERANCE = .01  # pixels: every export format writes at least eleven digits


# ---------------------------------------------------------------- what an export writes

def has_marks(photo, task):
    """Whether a photo has a mark a person could lose, confirmed or not. A name that waits for an answer (an inspection
    sent the photo back with it, or an earlier import had several) says as much as a box: somebody saw a defect."""
    if photo.get("pendingLabel") or photo.get("importedImageLabels"):
        return True
    if task == "detection":
        return bool(photo.get("boxes"))
    if task == "segmentation":
        if "defectPixels" in photo:
            return any(photo["defectPixels"].values())
        return bool(photo.get("maskPng"))
    return bool(photo.get("label"))


def exported(photo, task, *, omit_names=False):
    """The part of a photo's export record that lets a later import read it back as it was."""
    from .access import LOCAL_OPERATOR_ID

    record = dict(sha256=photo.get("sha256"))
    if task in ("detection", "segmentation") and photo.get("reviewed") and not has_marks(photo, task):
        record["confirmedEmpty"] = True
    if omit_names:
        record["workerNamesOmitted"] = True
        return record
    # The account of a single-user installation names nobody.
    if photo.get("reviewedBy") not in (None, LOCAL_OPERATOR_ID) and photo.get("reviewedAt"):
        record.update(reviewedBy=photo["reviewedBy"], reviewedAt=photo["reviewedAt"])
    if task == "detection":
        # With its place: after a change in another tool a box has no known author any more.
        authors = [{k: b[k] for k in ("cls", "x", "y", "w", "h", "createdBy", "createdAt") if k in b}
                   for b in photo.get("boxes", []) if b.get("createdBy") not in (None, LOCAL_OPERATOR_ID)]
        if authors:
            record["boxAuthors"] = authors
    return record


# ---------------------------------------------------------------- pairing an export with photos

@dataclass
class Pairing:
    """The labels of an export, name by name: which photo each exported name stands for."""
    names: dict = field(default_factory=dict)     # exported path -> path of its photo, None when it must stay unpaired
    records: dict = field(default_factory=dict)   # path of a photo -> its export record
    stored: dict = field(default_factory=dict)    # path of a photo that is only in the project -> its id
    how: Counter = field(default_factory=Counter)
    changed: list = field(default_factory=list)   # the photo of that name has other content
    ambiguous: list = field(default_factory=list)
    manifests: set = field(default_factory=set)
    added: set = field(default_factory=set)       # exported paths given to the label readers only
    sizes: dict = field(default_factory=dict)


def own_records(entries, read):
    """{exported path: record} of every record an export of this product wrote, and the manifests they came from."""
    found, manifests = {}, set()
    for path, upload in entries.items():
        if path.suffix.lower() != ".json":
            continue
        raw = read(upload)
        if b'"originalName"' not in raw or b'"photoId"' not in raw:
            continue
        try:
            document = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        rows = document if isinstance(document, list) else document.get("images") if isinstance(document, dict) else None
        for row in rows if isinstance(rows, list) else []:
            if not (isinstance(row, dict) and all(isinstance(row.get(k), str) for k in
                                                  ("photoId", "file_name", "originalName"))
                    and all(type(row.get(k)) is int and row[k] > 0 for k in ("width", "height"))):
                continue
            try:
                name = path.parent / store.safe_relative_path(row["file_name"])
            except ApiV2Error:
                continue
            found.setdefault(name, row)
            if path.name == MANIFEST:
                manifests.add(path)
    return found, manifests


def pair(records, manifests, images, hashes, state):
    """Find the photo of every record: among the photos sent along first, else among the photos of the project.

    With a content hash in the record only a photo with that content is paired. A photo that has the name and other
    content is another photo, or was changed since: its labels could be at a wrong place. An export of an earlier
    version has no hash, so the name and the size decide.
    """
    result = Pairing(manifests=manifests)
    by_digest, by_name, stored_digest = defaultdict(list), defaultdict(list), defaultdict(list)
    for path in images:
        by_digest[hashes[path]].append(path)
        by_name[path.name.casefold()].append(path)
    for pid, photo in state["photos"].items():
        stored_digest[photo.get("sha256")].append(pid)
    chosen = {}
    for name, row in records.items():
        digest, size = row.get("sha256"), (row["width"], row["height"])
        exported_name = [name] if name in images else by_name[name.name.casefold()]
        original = by_name[PurePosixPath(row["originalName"]).name.casefold()]
        same = by_digest[digest] if digest else None
        if same:
            named = next((g for g in ([p for p in exported_name if p in same], [p for p in original if p in same], same)
                          if g))
            how = ("exportedName" if named[0] in exported_name else
                   "originalName" if named[0] in original else "content")
            chosen[name] = (named[0], how, None) if len(named) == 1 else None
        elif exported_name or original:
            named = exported_name or original
            if digest or len(named) == 1 and images[named[0]] != size:
                result.changed.append(str(named[0]))
                result.names[name] = None
            else:
                chosen[name] = ((named[0], "exportedName" if exported_name else "originalName", None)
                                if len(named) == 1 else None)
        else:
            photo = state["photos"].get(row["photoId"])
            fits = photo and (photo.get("width"), photo.get("height")) == size and (
                photo.get("sha256") == digest if digest else photo["file"] == row["originalName"])
            pids = [row["photoId"]] if fits else stored_digest[digest] if digest else []
            if len(pids) == 1:
                chosen[name] = (None, "project", pids[0])
            elif pids:
                chosen[name] = None
    # Two records of one photo can have contradictory labels: no choice is made between them.
    claims = Counter(target[2] or target[0] for target in chosen.values() if target)
    for name, target in chosen.items():
        if target is None or claims[target[2] or target[0]] > 1:
            result.ambiguous.append(records[name]["originalName"])
            result.names[name] = None
            continue
        path, how, pid = target
        if pid is not None:
            path = PurePosixPath(state["photos"][pid]["file"])
            if path in images or path in result.stored:
                path = name  # Two photos of one name in different label folders.
            result.stored[path] = pid
            result.sizes[path] = (records[name]["width"], records[name]["height"])
        result.names[name] = path
        result.records[path] = records[name]
        result.how[how] += 1
    return result


def blank(size):
    """The LabelMe reader opens the photo of a record for its size only."""
    out = io.BytesIO()
    Image.new("1", size).save(out, "PNG")
    out.seek(0)
    return SimpleNamespace(file=out)


def offer(pairing, records, entries, images, *, with_files):
    """Show the label readers every paired photo under its exported name. ``settle`` takes the names back."""
    entries = dict(entries)
    for name, path in pairing.names.items():
        if name in images:
            continue
        # A record that must stay unpaired is read too, so that its labels are not taken for those of another photo.
        size = (images[path] if path in images else pairing.sizes[path] if path is not None
                else (records[name]["width"], records[name]["height"]))
        images[name] = size
        pairing.added.add(name)
        if with_files:
            entries[name] = blank(size)
    return entries


def settle(pairing, images, rows, unmatched, faulty_photos):
    """Give the labels read under an exported name to the photo itself."""
    for name, path in pairing.names.items():
        if name == path:
            continue
        labels = rows.pop(name, None)
        if name in faulty_photos:
            faulty_photos.discard(name)
            if path is not None:
                faulty_photos.add(path)
        if labels is None or path is None:
            continue
        if path in rows:
            raise ApiV2Error(422, "invalid_labels", "이름표의 형식 또는 사진 크기를 확인하십시오.",
                             details={"relativePath": str(path)})
        rows[path] = labels
    for name in pairing.added:
        images.pop(name, None)
    images.update(pairing.sizes)  # The photos that are only in the project.
    unmatched.difference_update(str(path) for path in pairing.manifests)


# ---------------------------------------------------------------- who labelled

def accounts(request):
    """The accounts of this installation. A single-user installation has none."""
    found = getattr(getattr(request.app, "state", None), "team_accounts", None) if hasattr(request, "app") else None
    return set(found.display_names()) if found is not None else set()


def _envelope(box, polygons):
    if box is not None and len(box) == 4:
        return [float(v) for v in box]
    points = [point for polygon in polygons for point in polygon]
    if not points:
        return None
    xs, ys = zip(*points)
    return [min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)]


def box_authors(record, rows, known, now):
    """Per label of a photo ``{createdBy, createdAt}`` or None: the author the file names for the box of this kind at
    this place, when that account exists here."""
    listed = (record or {}).get("boxAuthors")
    if not known or not isinstance(listed, list):
        return [None] * len(rows)
    buckets = defaultdict(list)
    for entry in listed:
        try:
            place = [float(entry[k]) for k in ("x", "y", "w", "h")]
            if entry["createdBy"] in known and all(map(math.isfinite, place)):
                buckets[entry["cls"], round(place[0]), round(place[1])].append((place, entry))
        except (KeyError, TypeError, ValueError):
            continue
    result = []
    for cls, box, polygons, _ in rows:
        place, found = _envelope(box, polygons), None
        near = [] if place is None or not all(map(math.isfinite, place)) else [
            item for dx in (0, -1, 1) for dy in (0, -1, 1)
            for item in buckets.get((cls, round(place[0]) + dx, round(place[1]) + dy), ())
            if all(abs(a - b) < TOLERANCE for a, b in zip(item[0], place))]
        # Two boxes at one place by two people: nobody can say which one is which.
        if near and len({entry["createdBy"] for _, entry in near}) == 1:
            entry = near[0][1]
            found = dict(createdBy=entry["createdBy"], createdAt=_time(entry.get("createdAt")) or now)
        result.append(found)
    return result


def _time(value):
    try:
        return value if isinstance(value, str) and datetime.fromisoformat(value) else None
    except ValueError:
        return None


def origin(record, known, actor, at, jid, source):
    """How the labels of a photo came here. ``reviewedBy`` of a photo confirmed by an import names the person who
    vouched for the import and has no time; this record says so, and who confirmed the photo where it came from."""
    result = dict(by=actor, at=at, receipt=jid, format=source)
    who, when = (record or {}).get("reviewedBy"), (record or {}).get("reviewedAt")
    if who in known and (record or {}).get("reviewed") is not False:
        result["sourceReviewer"] = who
        if type(when) in (int, float) and math.isfinite(when):
            result["sourceReviewedAt"] = when
    return result


# ---------------------------------------------------------------- photos the project has already

class Stored:
    """Find the photos of the project that are the same photo as an incoming one."""

    def __init__(self, project, state):
        self.project, self.photos = project, state["photos"]
        self.bytes, self.pixels = defaultdict(list), defaultdict(list)
        for pid, photo in self.photos.items():
            if photo.get("sha256"):
                self.bytes[photo["sha256"]].append(pid)
            if pixels := duplicate_labels.picture(state, photo):
                self.pixels[pixels].append(pid)

    def same(self, digest, pixels, size):
        if self.bytes.get(digest):
            return self.bytes[digest]
        if self.project["task"] in ("classification", "anomaly"):
            return self.pixels.get(pixels, [])
        # A box or mask also needs the original coordinate system.
        return [pid for pid in self.pixels.get(pixels, ())
                if (self.photos[pid].get("width"), self.photos[pid].get("height")) == size and self._upright(pid)]

    def _upright(self, pid):
        """Equal pixels in a file that is shown turned: a place in one photo is another place in the other."""
        try:
            with Image.open(store.photo_path(self.project, self.photos[pid])) as image:
                return image.getexif().get(274, 1) == 1
        except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
            return False


def refusal(request, project, state, pid):
    """Why an import may not label this photo of the project, or None. The same protections as an edit by hand, and
    only the person who added a photo, a manager or an administrator labels it through an import."""
    from . import access, legacy_inputs, prelabel

    photo = state["photos"][pid]
    if photo.get("sha256") in state.get("fieldHoldout", {}):
        return "holdout"
    if pid in state.get("expertFlags", {}):
        return "expert"
    if photo.get("smartProposal") or photo.get("smartSeed"):
        return "proposal"
    if not access.can_delete_photo(state, getattr(request.state, "team_actor", None), photo):
        return "not_yours"
    try:
        access.check_photo_claim(request, state, pid)
    except ApiV2Error:
        return "claimed"
    try:
        prelabel.require_separate_confirmation(project, state, pid)
    except ApiV2Error:
        return "proposal"
    try:
        legacy_inputs.require_readable(photo)
        original = store.photo_path(project, photo)
        if (original.is_symlink() or original.parent.is_symlink() or not original.is_file()
                or store.sha256_file(original) != photo["sha256"]):
            return "unreadable"
    except (ApiV2Error, OSError):
        return "unreadable"
    return None


REPLACED = ("reviewedBy", "reviewedAt", "pendingLabel", "importedImageLabels", "labelmeShapes", "importOrigin")


def takes_a_miss_away(project, state, payload, targets):
    """The files whose labels would no longer show a defect that a model missed on that photo. One person may not do
    that, by hand or with a file (``label_requests.refuse_missed_to_good``). The labels are read as if they were
    confirmed: imported as unconfirmed they would take the defect from the photo as well."""
    from .label_requests import refuse_missed_to_good

    paths = {pid: path for path, pid in targets.items()}
    before, after = {pid: state["photos"][pid] for pid in paths}, {}
    for pid, path in paths.items():
        photo = {key: value for key, value in before[pid].items() if key not in REPLACED} | payload[path]
        if project["task"] == "classification":
            photo["label"] = payload[path].get("label") or payload[path].get("pendingLabel")
        else:
            photo["reviewed"] = True
        after[pid] = photo
    found = set()
    while after:
        try:
            refuse_missed_to_good(project, state, before, after)
            break
        except ApiV2Error as exc:
            if exc.code != "label_confirmation_required":
                raise
            # It names the photos that would become good, and only without any the ones whose marks leave the place.
            found.update(exc.details["photoIds"])
            after = {pid: photo for pid, photo in after.items() if pid not in found}
    return {paths[pid] for pid in found}


def attach(request, project, state, payload, targets):
    """Put the labels on the photos in ``state`` and commit it. The caller holds the project lock and has made every
    check. An import never confirms at a time: that a person looked at the photo here is not known."""
    labels = {}
    for path, pid in targets.items():
        photo, annotation = state["photos"][pid], dict(payload[path])
        for key in REPLACED:
            photo.pop(key, None)
        if project["task"] == "classification":
            labels[pid] = annotation.pop("label", None)
        photo.update(annotation, revision=photo.get("revision", 0) + 1)
        routes.register_imported_classes(state, annotation)
    if labels:
        _relabel(project, state, labels)
    else:
        store.write_state(project, state)


def _relabel(project, state, labels):
    """Move the files of all photos to the folders of their labels and commit, all or none (``moves.recover``)."""
    root, taken, plan = store.v2_dir(project), {}, []
    known = set(store.all_labels(state))
    for pid, label in labels.items():
        photo = state["photos"][pid]
        if label is not None and label not in known:
            normal = store.normal_label(state)
            if normal and not known and store.label_key(normal) == store.label_key(label):
                label = normal  # The project named its good label before its first photo had one.
            label_names.add(project, state, [label], source="file")
            known.add(label)
        if photo["label"] == label:
            continue
        if photo["label"] and photo["label"] not in state.setdefault("labels", []):
            state["labels"].append(photo["label"])  # An emptied label stays until a person deletes it.
        folder = store.photos_dir(project) / store.class_folder(label) if label else store.unlabeled_dir(project)
        if folder not in taken:
            taken[folder] = {p.name.casefold() for p in folder.iterdir()} if folder.exists() else set()
        source = store.photo_path(project, photo)
        name = store.free_file_name(folder, photo["file"], taken[folder])
        plan.append((pid, str(source.relative_to(root)), str((folder / name).relative_to(root))))
        photo.update(label=label, file=name, storageFolder=store.class_folder(label) if label else None)
        if label is None:
            photo["split"] = None
    if plan:
        journal = moves.journal(project)
        pending = journal.with_suffix(".tmp")
        with pending.open("w", encoding="utf-8") as stream:
            json.dump(plan, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(pending, journal)
    try:
        for _, before, after in plan:
            (root / after).parent.mkdir(exist_ok=True)
            os.replace(root / before, root / after)
            moves._remove_empty(project, (root / before).parent)
        routes._assign(project, state)
        store.write_split_manifest(project, state)
        store.write_state(project, state)
        if plan:
            moves.journal(project).unlink()
    except BaseException:
        moves.recover(project)
        raise
