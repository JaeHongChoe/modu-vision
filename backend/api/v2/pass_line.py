"""Which classification models can get a pass line, and what a person is told when the model cannot.

Automatic pass of a classifier needs a pass line: a cutoff fixed on the training photos alone, above every training
defect of every kind. The number of labels does not matter. The frozen classifier gets one by cross-fitting (``backend/engine/frozen_classifier_fit.py``). The fine-tuned classifiers choose their epoch
with the validation labels, so nothing independent is left to fix a cutoff with (``backend/engine/getitune_fit.py``
records ``cutoff=None``), and no number of further photos changes that. The sentences here therefore name the kind of
model and the training that works, never more defect photos."""
from __future__ import annotations

from typing import NamedTuple

from . import release_answers, store

FROZEN = "frozen_resnet18"
ENOUGH = 40
"""Photos per label below which more photos come before every other advice (``fewPhotos`` in web/src/messages.weak.ts)."""
EARLIER = "이름표가 3개 이상이면 합격 기준을 정하지 않던 이전 버전에서 학습한 모델입니다."
CONFIRMED = "모델이 양품으로 본 사진은 모두 사람이 확인합니다."


def _names():
    from .training_options import DISPLAY_NAMES
    return DISPLAY_NAMES


def without_line(model):
    """Whether this classification recipe never gets a pass line."""
    from .training_options import MODELS
    return model in MODELS["classification"]


def _fast(again=True):
    return f"학습 설정에서 ‘{_names()[FROZEN]}’를 선택해 {'다시 ' if again else ''}학습하십시오."


def fewest(labels):
    """``(label, photos)`` of the label with the fewest photos when that is under ``ENOUGH``, or None.
    ``labels``: photos by label."""
    known = [(count, name) for name, count in (labels or {}).items() if type(count) is int and count > 0]
    return (min(known)[1], min(known)[0]) if known and min(known)[0] < ENOUGH else None


class Help(NamedTuple):
    """One advice: its sentence, where a person does it (``ModelUse.step``) and the label with too few photos."""
    action: str
    step: str
    label: str | None = None


def helps(labels, facts):
    """The one step that changes something for a classification model that is not good enough (``Help``), or None.

    ``labels``: photos by label today. ``facts``: ``validationPolicy`` of the model. The fast classifier learns the same
    thing from the same photos again, so a further training alone is never the advice for it."""
    from .verdict import NO_CUTOFF_FAMILY
    if few := fewest(labels):
        return Help(f"‘{few[0]}’ 사진이 {few[1]:,}장입니다. 이름표마다 {ENOUGH}장 이상이 되도록 사진을 추가한 뒤 다시 학습하십시오.",
                    "photos", few[0])
    if facts.get("source") != "training_crossfit":
        return None
    if facts.get("noPassLine") and (facts.get("reason") in NO_CUTOFF_FAMILY
                                    or (facts.get("passLine") or {}).get("cause") == "model_kind"):
        if _obstacle():
            return Help(f"관리자에게 ‘{_names()[FROZEN]}’ 설치를 요청한 뒤 다시 학습하십시오.", "install")
        return Help(_fast(), "settings")
    return Help("이름표가 맞는지 확인하고 놓치기 쉬운 불량과 비슷하게 보이는 양품 사진을 추가한 뒤 다시 학습하십시오.", "photos")


def default_refusal(state):
    """Why the default training of a classification project is not the frozen classifier, or None when it is.

    ``state``: the project state with the splits of the coming training. ``labels``: fewer than two labels or missing training photos,
    ``photos``: more training photos than the frozen classifier is the default for, ``not_installed``: its files are
    not on this server."""
    from . import training_options
    if not training_options.frozen_available():
        return "not_installed"
    train = [p["label"] for p in state["photos"].values() if p.get("label") and p.get("split") == "train"]
    if len(set(train)) < 2 or len(store.all_labels(state)) != len(set(train)):
        return "labels"
    return "photos" if len(train) > training_options.FROZEN_MAX_TRAIN_PHOTOS and training_options.starts_from_file("efficientnet_b0") else None


def default_model(state):
    """The recipe a training without options would use now, with the shares that training would split by."""
    from . import splits, training_options
    custom = splits.chosen("classification", state)
    assigned = splits.assign("classification", state["photos"], splits.record(state), state=state,
                             sticky=not custom, **(custom or dict(seed=store.SPLIT_SEED)))
    photos = {pid: dict(label=photo.get("label"), split=assigned.get(pid)) for pid, photo in state["photos"].items()}
    return training_options.MODELS["classification"][0] if default_refusal(dict(state, photos=photos)) else FROZEN


def _obstacle():
    """Why no training of this project can produce a pass line, or None when choosing the frozen classifier does.

    The limit on training photos decides the default only: a chosen frozen classifier trains with any number."""
    from . import training_options
    return None if training_options.frozen_available() else f"이 서버에 ‘{_names()[FROZEN]}’가 설치되지 않아"


def before_training(state, model):
    """The one sentence shown before a training whose model cannot get a pass line. None when it can, and in a
    project without a good label, where no photo passes automatically at all."""
    from .verdict import project_normal_classes
    labels = store.all_labels(state)
    if not without_line(model) or not project_normal_classes(labels, state):
        return None
    name = _names()[model]
    if obstacle := _obstacle():
        held = release_answers.said("자동 합격이 열리지 않으며", "합격 후보를 내지 않으며")
        return (f"‘{name}’ 모델에는 합격 기준을 정할 수 없어 {held}, {obstacle} "
                "지금은 합격 기준을 정할 수 있는 모델을 학습할 수 없습니다.")
    use = release_answers.said("자동 합격이 열리지 않으므로, 자동 합격을 사용하려면",
                               "합격 후보를 내지 않으므로, 합격 후보를 보려면")
    return (f"‘{name}’ 모델에는 합격 기준을 정할 수 없어 {use} "
            f"학습 설정에서 ‘{_names()[FROZEN]}’를 선택해 학습해야 합니다.")


def before_default(state, single=False):
    """Both sentences for a start without options: ``passLineNotice`` for the training itself and
    ``comparisonPassLineNotice`` for the automatic comparison, whose further candidates are fine-tuned classifiers
    even where the default is the frozen one. Nothing is said before two labels have photos: the kind is open then.
    ``single``: nothing is compared here (``automatic_training.single_reason``), so none of them can be chosen."""
    from .training_options import search_choices
    from .verdict import project_normal_classes
    if len({p["label"] for p in state["photos"].values() if p.get("label")}) < 2:
        return {}
    model = default_model(state)
    notice = before_training(state, model)
    out = dict(passLineNotice=notice)
    if not single and not notice and not without_line(model) and project_normal_classes(store.all_labels(state), state):
        kinds = dict.fromkeys(plan.model for plan in search_choices(dict(task="classification"), state))
        names = " 또는 ".join(f"‘{_names()[kind]}’" for kind in kinds if without_line(kind))
        held = release_answers.said("자동 합격이 열리지 않습니다.", "합격 후보를 내지 않습니다.")
        out["comparisonPassLineNotice"] = (
            f"자동 비교에서 {names} 모델이 선택되면 그 모델에는 합격 기준을 정할 수 없어 {held}")
    return out


def after_training(meta, reason=None):
    """What the holder of a model without a pass line can do: ``dict(cause, retrain, advice)``.

    ``meta``: the model's metadata. ``reason``: ``classification_gate.missing_cutoff_reason``. ``retrain``: a further
    training can open the pass. The cause is ``model_kind`` (also for a fast classifier of the versions that gave no line
    to three or more labels), or ``training_photos`` when a model that normally gets a line found none in its photos."""
    model = meta.get("recipe")
    if reason == "more_than_two_labels":
        if obstacle := _obstacle():
            return dict(cause="model_kind", retrain=False,
                        advice=f"{EARLIER} {obstacle} 지금은 합격 기준을 정할 수 있는 모델을 학습할 수 없습니다.")
        return dict(cause="model_kind", retrain=True, advice=f"{EARLIER} {_fast()}")
    if not without_line(model):
        if short := (meta.get("passGate") or {}).get("shortLabels"):
            names = ", ".join(f"‘{name}’" for name in short)
            return dict(cause="training_photos", retrain=True, advice=(
                f"{names} 이름표의 서로 다른 사진이 모자라 합격 기준을 정하지 못했습니다. "
                "그 이름표의 서로 다른 부품 사진을 추가한 뒤 다시 학습하십시오."))
        return dict(cause="training_photos", retrain=True, advice=(
            "학습 사진으로 합격 기준을 정하지 못했습니다. 학습 사진의 이름표가 맞는지 확인한 뒤 다시 학습하십시오."))
    name = _names()[model]
    outcome = release_answers.said("자동 합격이 열리지 않습니다.", "합격 후보를 내지 않습니다.")
    held = f"‘{name}’ 모델에는 합격 기준을 정할 수 없어 {outcome}"
    if obstacle := _obstacle():
        return dict(cause="model_kind", retrain=False,
                    advice=f"{held} {obstacle} 지금은 합격 기준을 정할 수 있는 모델을 학습할 수 없습니다.")
    return dict(cause="model_kind", retrain=True,
                advice=f"{held} {_fast()}")
