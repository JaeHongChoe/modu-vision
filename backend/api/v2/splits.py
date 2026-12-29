"""One routine that puts the photos of a project into train, val and test, for every task and both training paths.

Three rules hold everywhere:

- The same picture and the same part stay together (``part_groups``): equal file bytes, equal decoded pixels
  (``pixelSha256``) or the same part key.
- A photo that took part in an earlier training keeps the split recorded for it then
  (``frozenTrainingSplits``, by file hash), and its whole group with it. The record is only added to
  (``remember``). A photo that lost its label or was removed and comes back finds its recorded split again.
- Every other group goes to the split that is furthest below its share of the whole project, recorded photos
  included. So a test part that is still empty is filled first.

A project of ``WITH_TEST`` photos or more always has a test share: shares without one, stored by an earlier version or
chosen by a person, end there (``chosen``) and the default shares apply to the photos added from then on.

One photo cannot keep its side: a photo an anomaly model learned as good that turns out to be a defect. Such a model
never learns from defects, and the photo has been seen, so it goes to validation, where it can only make the cutoff
stricter. It never goes to test, and its record stays as it is.
"""
import hashlib
import math
from collections import defaultdict

from pydantic import BaseModel

from backend import release_gate

from .duplicate_labels import picture
from .errors import ApiV2Error
from . import release_answers
from .release_answers import NotShown

SPLITS = ("train", "val", "test")
SEED = 42
WITH_TEST = 30
"""From this many labelled photos on the default split has a test part."""


def default_ratios(count):
    return (.70, .15, .15) if count >= WITH_TEST else (.75, .25, 0.)


def chosen(task, state, *, total=None):
    """The shares stored for this project, ``{ratios, seed}``, or None when the default ones apply.

    Every reader of the stored shares asks here. From ``WITH_TEST`` photos on a stored test share of 0 counts as not
    set. An earlier version stored it by itself at the first patch or synthesis training of a small project, in the
    same form as a person's choice, so both end alike. Photos of earlier trainings keep their side."""
    stored = state.get("customSplit")
    if stored and not stored["ratios"][2] and (total >= WITH_TEST if total is not None else needs_test(task, state)):
        return None
    return stored


def needs_test(task, state):
    """Whether the project is large enough that shares without a test part are refused."""
    photos = state["photos"]
    if hasattr(photos, "sides") and task in ("classification", "anomaly"):
        return sum(n for (label, _), n in photos.sides().items() if label) >= WITH_TEST
    return sum(takes_part(task, photo) for photo in photos.values()) >= WITH_TEST


def photos_for(task, state, split, count):
    """Labelled photos the project needs in all for ``count`` of them to be in ``split`` at the shares in use."""
    index, stored = SPLITS.index(split), chosen(task, state)
    ratios = stored["ratios"] if stored else default_ratios(0)
    if not ratios[2] and (not ratios[index] or count / ratios[index] >= WITH_TEST):
        ratios = default_ratios(WITH_TEST)  # shares without a test part end before that many photos
    return math.ceil(round(count / ratios[index], 6))


def part_groups(photos, state=None):
    """[[photo id, ...]] of photos that must share a split, in the same order as a project draw."""
    from . import store
    ordered = store.draw_order(photos)
    parent = {pid: pid for pid in photos}

    def root(pid):
        while pid != parent[pid]:
            parent[pid] = parent[parent[pid]]
            pid = parent[pid]
        return pid

    seen = {}
    for pid in ordered:
        photo = photos[pid]
        for field, value in (("file", photo.get("sha256")), ("picture", picture(state, photo)),
                             ("part", photo.get("groupKey"))):
            if value and (first := seen.setdefault((field, value), pid)) != pid:
                parent[root(pid)] = root(first)
    groups = defaultdict(list)
    for pid in ordered:
        groups[root(pid)].append(pid)
    return list(groups.values())


def record(state):
    """{file hash: split} of every earlier training.

    A training from before this record existed (it carries no input reference) left only the splits on the photos."""
    frozen = state.get("frozenTrainingSplits") or {}
    if frozen or not any(job.get("kind") == "training" and not job.get("inputReference")
                         for job in (state.get("jobs") or {}).values()):
        return frozen
    if hasattr(state["photos"], "scan"):
        return {digest: side for _, _, side, digest in state["photos"].scan() if digest and side in SPLITS}
    return {p["sha256"]: p["split"] for p in state["photos"].values() if p.get("sha256") and p.get("split") in SPLITS}


def remember(kept, used):
    """Add the splits of a training to the record; a recorded value is never replaced."""
    for digest, split in used.items():
        kept.setdefault(digest, split)


def allowed(task, label, recorded):
    """The split a photo with this record takes now (see the module text for the one exception)."""
    return "val" if task == "anomaly" and label == "defect" and recorded == "train" else recorded


def takes_part(task, photo):
    """Whether a training uses the photo at all: a label, or for boxes and masks a finished review."""
    return bool(photo.get("reviewed") if task in ("detection", "segmentation") else photo.get("label"))


def _group_label(photos, ids):
    return "defect" if any(photos[pid].get("label") == "defect" for pid in ids) else None


def changed_photos(task, photos, kept, state=None):
    """Photos whose split differs from the one an earlier training recorded for them."""
    changed = []
    for ids in part_groups(photos, state):
        label = _group_label(photos, ids)
        for pid in ids:
            split, recorded = photos[pid].get("split"), kept.get(photos[pid].get("sha256"))
            if split and recorded and split not in (recorded, allowed(task, label, recorded)):
                changed.append(pid)
    return changed


def divided_groups(photos, state=None):
    """Groups of the same picture or part whose photos are in more than one split."""
    return [ids for ids in part_groups(photos, state) if len({photos[pid].get("split") for pid in ids} - {None}) > 1]


def _listed(photos, ids):
    names = [str(photos[pid].get("name") or photos[pid].get("file") or pid) for pid in ids]
    return ", ".join(names[:3]) + (f" 외 {len(names) - 3}장" if len(names) > 3 else "")


def require_recorded_groups(task, state, kept):
    photos = state["photos"]
    divided = []
    for ids in part_groups(photos, state):
        if len(ids) < 2:
            continue
        label = _group_label(photos, ids)
        sides = {allowed(task, label, kept[p["sha256"]]) for pid in ids
                 if takes_part(task, p := photos[pid]) and p.get("sha256") in kept}
        if len(sides) > 1:
            divided.append(ids)
    _refuse_divided(photos, divided)


def require_consistent(task, photos, kept, state=None):
    """The two checks before every training, one-button or advanced: no photo has left the split an earlier training
    recorded for it, and no picture or part is on two sides. ``assign`` satisfies both in ordinary use."""
    changed = changed_photos(task, photos, kept, state)
    if changed:
        raise ApiV2Error(
            422, "split_record_changed",
            f"이전 학습에 쓴 사진의 분할이 기록과 다릅니다: {_listed(photos, changed)}. "
            "해당 사진의 이름표를 해제한 뒤 다시 지정하면 기록된 분할로 돌아갑니다. "
            "같은 안내가 이어지면 새 프로젝트에서 학습하십시오.")
    _refuse_divided(photos, divided_groups(photos, state))


def _refuse_divided(photos, divided):
    if divided:
        raise ApiV2Error(
            422, "split_group_divided",
            f"같은 사진 또는 같은 부품의 사진이 이전 학습에서 서로 다른 분할에 쓰였습니다: {_listed(photos, divided[0])}"
            + (f" 등 {len(divided)}묶음" if len(divided) > 1 else "") + ". "
            "중복 사진 화면에서 한 장만 남기거나 부품 키를 고친 뒤 다시 시작하십시오.")


def warm_assignment(project, state, parent, custom):
    """Return a draw with the parent's sides reserved, or None to use the ordinary project draw.

    Keep these constraints local to this start. The ordinary receipt remembers the files actually used only after
    preparation succeeds. An old row can tie a returned picture to a different view of the same part.
    """
    from .model_manifests import learned_inputs

    task, photos = project["task"], state["photos"]
    learned = {f"ancestor:{i}": row for i, row in enumerate(learned_inputs(project, state, parent))}
    if not learned:
        return None
    kept = dict(record(state))
    reserved = []

    def refuse(ids, reason):
        raise ApiV2Error(422, "invalid_training_option",
                         f"{_listed(photos, ids)} 사진은 이전 모델이 사용한 사진과 같거나 같은 부품을 찍은 사진입니다. "
                         f"{reason} 다른 부품의 사진을 추가하거나 이전 모델을 선택하지 않고 학습하십시오.")

    for ids in part_groups({**photos, **learned}, state):
        sides = {learned[pid]["split"] for pid in ids if pid in learned}
        if not sides:
            continue
        current = [pid for pid in ids if pid in photos and takes_part(task, photos[pid])]
        if not current:
            continue
        label = _group_label(photos, current)
        sides |= {kept[digest] for pid in current if (digest := photos[pid].get("sha256")) in kept}
        sides = {allowed(task, label, side) for side in sides}
        if len(sides) != 1:
            refuse(current, "이전 학습의 분할 기록이 서로 다릅니다.")
        side = sides.pop()
        for pid in current:
            if not (digest := photos[pid].get("sha256")):
                refuse(current, "사진의 분할 기록을 확인할 수 없습니다.")
            kept[digest] = side
        reserved.extend(current)
    if not reserved:
        return None

    ratios = custom["ratios"] if custom else default_ratios(sum(takes_part(task, p) for p in photos.values()))
    required = {s for s, share in zip(SPLITS, ratios) if share}
    sticky = task == "classification" and not custom
    assigned = assign(task, photos, kept, sticky=sticky, state=state, **(custom or {}))
    if sticky and required - set(assigned.values()):
        # Untrained imports may still move to fill a part that the parent's pictures had to leave.
        assigned = assign(task, photos, kept, state=state)
    for split, name in zip(SPLITS, ("학습", "검증", "시험")):
        if split in required and split not in assigned.values():
            refuse(reserved, f"이전 분할을 유지하면 {name} 사진이 없습니다.")
        if custom and split not in required and split in assigned.values():
            refuse(reserved, f"이전 분할과 {name} 비율이 맞지 않습니다.")
    for pid, side in assigned.items():
        photos[pid]["split"] = side
    return assigned


def _names(task, photo):
    if task == "detection":
        return {box["cls"] for box in photo.get("boxes") or ()}
    if task == "segmentation":
        return set(photo.get("defectPixels") or ())
    return {photo["label"]}


def _goals(task, stratum, n, ratios, custom):
    """How many of the ``n`` units of a stratum each split should hold."""
    if task == "anomaly":
        defect = "defect" in stratum
        if not custom:
            if defect:
                return dict(train=0, val=(n + 1) // 2, test=n // 2)
            hold = min(max(0, n - 1), max(2, round(.3 * n)))
            return dict(train=n - hold, val=(hold + 1) // 2, test=hold // 2)
        if defect:
            ratios = (0., *ratios[1:])
    total = sum(ratios)
    return {split: n * share / total for split, share in zip(SPLITS, ratios) if share}


def assign(task, photos, kept, *, ratios=None, seed=SEED, sticky=False, groups=None, placed=None, total=None, state=None):
    """{photo id: split} for every photo a training would use. The photos themselves are not changed.

    ``ratios`` are a person's own shares; without them the default of the task applies. ``sticky`` also keeps the
    split a photo already has although no training used it yet (classification shows splits from the import on).
    Photos of one group whose records disagree keep their own records: a training start refuses them by name.

    An import adds photos without reading the whole catalogue: it passes the ``groups`` it found, how many photos each
    label already has in each split (``placed``) and how many labelled photos there are in ``total``."""
    custom = ratios is not None
    if groups is None:
        groups = part_groups(photos, state)
    else:
        from . import store
        groups = [store.draw_order(photos, [pid for pid in ids if pid in photos]) for ids in groups]
    groups = [ids for ids in ([pid for pid in ids if pid in photos and takes_part(task, photos[pid])] for ids in groups)
              if ids]
    shares = ratios or default_ratios(total if total is not None else sum(map(len, groups)))
    dense = task in ("detection", "segmentation")
    names = [frozenset().union(*(_names(task, photos[pid]) for pid in ids)) for ids in groups]
    size = len if task == "classification" else lambda ids: 1

    def stratum(index):
        if task == "anomaly":
            return ("defect",) if "defect" in names[index] else ("good",)
        return ("defect" if names[index] else "good",) if dense and not custom else tuple(sorted(names[index]))

    assigned, strata = {}, defaultdict(list)
    counts = defaultdict(lambda: dict.fromkeys(SPLITS, 0),
                         {(label,): dict(bins) for label, bins in (placed or {}).items()})
    where = {split: set() for split in SPLITS}  # the groups of each split

    def put(index, split):
        assigned.update(dict.fromkeys(groups[index], split))
        counts[stratum(index)][split] += size(groups[index])
        where[split].add(index)

    pending = set()
    for index, ids in enumerate(groups):
        strata[stratum(index)].append(index)
        label = _group_label(photos, ids)
        own = {pid: allowed(task, label, kept[photos[pid]["sha256"]]) for pid in ids if photos[pid].get("sha256") in kept}
        if not own and sticky:
            present = {pid: photos[pid]["split"] for pid in ids if photos[pid].get("split") in SPLITS}
            first = min(present, key=lambda pid: (photos[pid].get("added_at", 0), pid), default=None)
            own = {first: present[first]} if present else {}
        if own:
            put(index, next(iter(own.values())))
            assigned.update(own)
        else:
            pending.add(index)

    def order(index):
        # A fresh import changes the id. The same bytes keep the same place in a seeded draw.
        pid = groups[index][0]
        key = photos[pid].get("sha256") or photos[pid].get("file") or pid
        return hashlib.sha256(f"{seed}:{key}".encode()).hexdigest()

    def give(index, split):
        put(index, split)
        pending.discard(index)

    if dense and not custom:
        # Training needs every class once, in a complete group.
        covered = set().union(*(names[i] for i in where["train"])) if where["train"] else set()
        for index in sorted(pending, key=lambda i: (-sum(_marks(task, photos[pid]) for pid in groups[i]), order(i))):
            if names[index] - covered:
                give(index, "train")
                covered |= names[index]
        # Each held-out part measures the location of at least one defect, as soon as training can spare one.
        for split in ("val", "test"):
            if not shares[SPLITS.index(split)] or any(names[i] for i in where[split]):
                continue
            spare = sorted((i for i in pending if names[i]), key=order)
            if spare:
                give(spare[0], split)
            elif split == "test":
                shares = default_ratios(0)  # a test part without a defect would measure nothing
            elif not where["val"] and pending:
                give(min(pending, key=order), "val")

    # On a tie validation goes first by default, so that a small label gets one; a person's own shares start with train.
    tie = SPLITS if custom else ("val", "test", "train")
    for key in sorted(strata):
        waiting = sorted((i for i in strata[key] if i in pending), key=order)
        if not waiting:
            continue
        goals = _goals(task, key, sum(counts[key].values()) + sum(size(groups[i]) for i in waiting), shares, custom)
        for index in waiting:
            if custom and not any(counts[key].values()) and goals.get("train"):
                best = "train"
            else:
                best = max((s for s in tie if goals.get(s)), key=lambda s: goals[s] - counts[key][s])
            give(index, best)
    return assigned


def drawn(task, state, *, sticky=False, ratios=None, seed=SEED):
    """``assign`` for the photos of a save (``photo_rows.Photos``): ``({photo: side} where it is another one than now, {(label,
    side): photos})``. The second is whole for an anomaly project only: it is not needed where every group has a side.

    A photo that is tied to no other one and has its side already (by the record, or ``sticky``) only counts. The others go
    through ``assign`` with these numbers, as the photos of an import do. ``task``: classification or anomaly."""
    photos = state["photos"]
    linked = photos.linked(state)
    if sticky:
        waiting = [pid for pid, label in photos.without_side() if label and pid not in linked]
        if not waiting and not linked:
            return {}, {}
        kept = record(state)
        # Where every group has a side, the shares are not asked, and nothing depends on the other photos.
        settled = not waiting and all(any(linked[pid]["split"] in SPLITS or linked[pid]["sha256"] in kept for pid in ids)
                                      for ids in part_groups({pid: p for pid, p in linked.items() if p["label"]}, state))
    else:
        kept, settled = record(state), False
    bins, sides, moved, waiting = {}, defaultdict(int), {}, []
    of = lambda label: ("defect" if label == "defect" else "good") if task == "anomaly" else label
    for pid, label, split, digest in () if settled else photos.scan():
        if pid in linked:
            continue
        side = None
        if label:
            if digest in kept:
                side = allowed(task, label, kept[digest])
            elif sticky and split in SPLITS:
                side = split
            else:
                waiting.append(pid)
                continue
            bins.setdefault(of(label), dict.fromkeys(SPLITS, 0))[side] += 1
        sides[label, side] += 1
        if side != split:
            moved[pid] = side
    photos.load(waiting)
    rows = {**linked, **{pid: photos[pid] for pid in waiting}}
    total = sum(n for (label, _), n in sides.items() if label) + sum(bool(photo.get("label")) for photo in rows.values())
    assigned = assign(task, rows, kept, ratios=ratios, seed=seed, sticky=sticky, groups=part_groups(rows, state),
                      placed=bins, total=total)
    for pid, photo in rows.items():
        side = assigned.get(pid)
        sides[photo.get("label"), side] += 1
        if side != photo.get("split"):
            moved[pid] = side
    return moved, dict(sides)


def _marks(task, photo):
    return len(photo.get("boxes") or ()) if task == "detection" else len(photo.get("defectPixels") or ())


class SplitNumbers(BaseModel):
    """What one set of shares gives, counted in photos."""
    ratios: list[float]
    """Shares of train, val and test. An anomaly model trains on good photos only and halves its defects by default."""
    trainPhotos: int
    trainDefects: int
    validationDefects: int
    testDefects: int


class HeldOutOutlook(BaseModel):
    """Before the first training: whether the test part can hold the defects automatic pass asks for (``held_out_outlook``)."""
    defects: int
    """Defect photos a training would use now."""
    minimum: int | None = None
    """Test defects the stored-evaluation condition needs in this project."""
    need: int | None = None
    """Defect photos the project needs in all for ``minimum`` of them to be test photos at the present shares. The
    default shares are taken as those from ``WITH_TEST`` photos on. None without a test share, and once the shares
    are fixed: photos of an earlier training keep their side, so a total says nothing then."""
    changeable: bool
    """Whether the shares can still be chosen. The first training fixes them."""
    now: SplitNumbers
    enough: SplitNumbers | None = None
    """The smallest test share, in whole percent, that reaches ``minimum`` while validation keeps its share and the
    training share stays at least as large as the test share. None when ``now`` reaches it, when no such share does,
    or when the shares are fixed."""
    notice: str | None = None
    """Once the shares are fixed and the parts of ``now`` are short of ``minimum``: the same sentences the pass condition shows
    (``designation.test_defects_missing``), with the number the coming training would have."""
    notShown: NotShown | None = None
    """Set while this release opens no automatic pass: ``minimum``, ``need`` and ``enough`` are None then."""


def held_out_outlook(task, state, *, sample=None):
    """The numbers a person needs before the first training fixes the shares, or None when defects cannot be told
    from good photos. It runs the routine that will split the photos, and recommends nothing.

    ``state``: the project state. Shares chosen for the coming training count as the present ones (``chosen``)."""
    from . import designation, verdict
    from .model_kind import job_model_kind

    photos = {pid: photo for pid, photo in state["photos"].items() if takes_part(task, photo)}
    if task == "classification":
        labels = {photo["label"] for photo in photos.values()}
        normal = verdict.project_normal_classes(labels, state)
        if labels and not normal:
            return None
        defective = {pid for pid, photo in photos.items() if photo["label"] not in normal}
    elif task in ("anomaly", "detection", "segmentation"):
        defective = {pid for pid, photo in photos.items()
                     if (photo["label"] == "defect" if task == "anomaly" else _names(task, photo))}
    else:
        return None
    kept, groups = record(state), part_groups(state["photos"], state)

    def split(ratios=None, seed=SEED):
        assigned = assign(task, photos, kept, ratios=ratios, seed=seed, groups=groups,
                          sticky=ratios is None and task == "classification")

        def count(side, of=photos):
            return sum(assigned.get(pid) == side for pid in of)
        # The default gives no test part when no defect can be spared for one.
        shares = ratios or default_ratios(len(photos) if "test" in assigned.values() else 0)
        if task == "anomaly" and not ratios and 0 < len(assigned) < WITH_TEST:
            # Even a small project holds back half its defects. There is no single default share for the two roles.
            shares = [count(side) / len(assigned) for side in SPLITS]
        return assigned, SplitNumbers(
            ratios=list(shares), trainPhotos=count("train"), trainDefects=count("train", defective),
            validationDefects=count("val", defective), testDefects=count("test", defective))

    custom = chosen(task, state)
    assigned, now = split(custom["ratios"], custom["seed"]) if custom else split()
    if sample is not None and assigned and not state.get("normalLabelRequired"):
        # The judgement and the independent-test outlook must describe this very same draw.
        if not custom or {key for key, share in zip(SPLITS, custom["ratios"]) if share} == set(assigned.values()):
            side = "test" if "test" in assigned.values() else "val"
            bad = now.testDefects if side == "test" else now.validationDefects
            sample.update(split=side, defects=bad, good=sum(s == side for s in assigned.values()) - bad)
    minimum = None if release_answers.closed() else designation.minimum_defects(state)
    changeable = not any(job["kind"] == "training" and job_model_kind(job) == "inspection"
                         for job in state.get("jobs", {}).values())
    out = HeldOutOutlook(defects=len(defective), minimum=minimum, changeable=changeable, now=now)
    if minimum is None:
        # How many defects a pass would ask for, and which shares would hold them, is of no use to anybody here. What the
        # coming training gets is.
        out.notShown = release_gate.AUTOMATIC_PASS_CODE
        return out
    if not changeable:
        # The evidence counts parts (``evidence_units``).
        parts = sum(any(pid in defective and assigned.get(pid) == "test" for pid in ids) for ids in groups)
        if parts < minimum:
            out.notice = designation.test_defects_missing(now.testDefects, minimum, parts)
        return out
    many = 10_000
    held = _goals(task, ("defect",), many, custom["ratios"] if custom else default_ratios(many), bool(custom)).get("test")
    if held:
        out.need = math.ceil(round(minimum * many / held, 6))
        if now.testDefects < minimum and out.need <= len(defective):  # whole parts and small labels round it down
            out.need = math.ceil(len(defective) * minimum / now.testDefects) if now.testDefects else None
    if now.testDefects >= minimum or len(defective) < minimum:
        return out
    validation = round(now.ratios[1] * 100)

    def with_test(percent):
        return split([(100 - validation - percent) / 100, validation / 100, percent / 100])

    # A larger test share means more test photos, up to the rounding of whole groups that the last loop settles.
    largest = min(99 - validation, (100 - validation) // 2)  # training keeps at least as much as the test part
    low, high = 1, largest
    while low < high:
        middle = (low + high) // 2
        low, high = (low, middle) if with_test(middle)[1].testDefects >= minimum else (middle + 1, high)
    for percent in range(max(1, low - 1), min(low + 3, largest + 1)):
        assigned, numbers = with_test(percent)
        # A training refuses shares that leave a part empty; a part without a defect teaches or measures nothing.
        if (numbers.testDefects >= minimum and numbers.validationDefects and set(assigned.values()) == set(SPLITS)
                and (task == "anomaly" or numbers.trainDefects)):
            out.enough = numbers
            break
    return out
