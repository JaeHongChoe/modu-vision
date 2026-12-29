"""Which classification models can get a pass line, and what a person is told when the model cannot.

Automatic pass of a classifier needs a pass line: a cutoff fixed on the training photos alone. The frozen classifier
gets one by cross-fitting (``backend/engine/frozen_classifier_fit.py``). The fine-tuned classifiers choose their epoch
with the validation labels, so nothing independent is left to fix a cutoff with (``backend/engine/getitune_fit.py``
records ``cutoff=None``), and no number of further photos changes that. The sentences here therefore name the kind of
model and the training that works, never more defect photos."""
from __future__ import annotations

from . import store

FROZEN = "frozen_resnet18"
THREE_LABELS = "이름표가 3개 이상이어서 합격선을 정할 수 없습니다. 자동 합격이 열리지 않으며 양품으로 판정한 사진도 사람이 확인합니다."


def _names():
    from .training_options import DISPLAY_NAMES
    return DISPLAY_NAMES


def without_line(model, labels=0):
    """Whether this classification recipe never gets a pass line."""
    from .training_options import MODELS
    return labels > 2 or model in MODELS["classification"]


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
    if not without_line(model, len(labels)) or not project_normal_classes(labels, state):
        return None
    if len(labels) > 2:
        return THREE_LABELS
    name = _names()[model]
    if obstacle := _obstacle():
        return (f"‘{name}’ 모델에는 합격선을 정할 수 없어 자동 합격이 열리지 않으며, {obstacle} "
                "지금은 합격선을 정할 수 있는 모델을 학습할 수 없습니다.")
    return (f"‘{name}’ 모델에는 합격선을 정할 수 없어 자동 합격이 열리지 않으므로, 자동 합격을 사용하려면 "
            f"학습 설정에서 ‘{_names()[FROZEN]}’를 선택해 학습해야 합니다.")


def before_default(state):
    """Both sentences for a start without options: ``passLineNotice`` for the training itself and
    ``comparisonPassLineNotice`` for the automatic comparison, whose further candidates are fine-tuned classifiers
    even where the default is the frozen one. Nothing is said before two labels have photos: the kind is open then."""
    from .training_options import MODELS
    from .verdict import project_normal_classes
    if len({p["label"] for p in state["photos"].values() if p.get("label")}) < 2:
        return {}
    model = default_model(state)
    notice = before_training(state, model)
    out = dict(passLineNotice=notice)
    if not notice and not without_line(model) and project_normal_classes(store.all_labels(state), state):
        name = _names()[MODELS["classification"][0]]
        out["comparisonPassLineNotice"] = (
            f"자동 비교에서 ‘{name}’ 모델이 선택되면 그 모델에는 합격선을 정할 수 없어 자동 합격이 열리지 않습니다.")
    return out


def after_training(meta, labels):
    """What the holder of a model without a pass line can do: ``dict(cause, retrain, advice)``.

    ``meta``: the model's metadata. ``labels``: how many labels the project has now. ``retrain``: a further training
    can open the pass. The cause is ``model_kind``, or ``training_photos`` when a model that normally gets a line
    found none in its training photos."""
    model = meta.get("recipe")
    if not without_line(model, labels):
        return dict(cause="training_photos", retrain=True, advice=(
            "학습 사진으로 합격선을 정하지 못했습니다. 학습 사진의 이름표가 맞는지 확인한 뒤 다시 학습하십시오."))
    if labels > 2:
        return dict(cause="model_kind", retrain=False, advice=THREE_LABELS)
    name = _names()[model]
    held = f"‘{name}’ 모델에는 합격선을 정할 수 없어 자동 합격이 열리지 않습니다."
    if obstacle := _obstacle():
        return dict(cause="model_kind", retrain=False,
                    advice=f"{held} {obstacle} 지금은 합격선을 정할 수 있는 모델을 학습할 수 없습니다.")
    return dict(cause="model_kind", retrain=True,
                advice=f"{held} 학습 설정에서 ‘{_names()[FROZEN]}’를 선택해 다시 학습하십시오.")
