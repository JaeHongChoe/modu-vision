"""Where a file that a stored list names lies in the present project.

A trained model keeps the list of its training files (``getitune-input.json``, for an anomaly model
``patchcore-input.json``) with full paths, and a move of the server leaves the list as it was written. The front part of
such a path is a place, never a proof: at that place another server may keep other pictures under the same names. What
stands behind the project's data folder is the same after a move, so it is looked for in the present project. The place
the path itself names is never opened."""
import os
from pathlib import Path

DATA = "v2"


class MissingPicture(ValueError):
    """A picture that an evaluation needs is not in the present project. Nothing was evaluated."""
    code, details = "evaluation_input_missing", None


class ChangedPicture(MissingPicture):
    """A picture that an evaluation needs is not the photo of the training, or nothing can show that it is."""
    code = "photo_integrity"

    def __init__(self, name, changed):
        said = f"학습 이후 사진이 없어졌거나 바뀌어 평가하지 않았습니다: {name}. 다시 학습하십시오."
        if changed == "original":
            said = (f"보관한 사진 원본이 없거나 내용이 달라 평가하지 않았습니다: {name}. "
                    "관리자에게 사진 폴더 확인과 재색인을 요청하십시오.")
        super().__init__(said)
        self.details = dict(evaluationPhoto=name, changed=changed)


class UnreadableRecord(MissingPicture):
    """The record of the training that names its photos cannot be read."""
    code = "manifest_integrity"


def present(project_dir, stored):
    """The path in the present project of what stands behind the last ``/v2/`` of ``stored``, or None: no full path, no
    such part, or behind it nothing, an empty part, ``.`` or ``..``. Whether the file is there and is no link that
    leads elsewhere is for the caller to ask."""
    parts = os.fspath(stored).replace(os.sep, "/").split("/")
    at = max((n for n, part in enumerate(parts) if part == DATA), default=None)
    rest = parts[at + 1:] if at else []
    if not Path(stored).is_absolute() or not rest or {"", ".", ".."} & set(rest):
        return None
    return Path(project_dir).joinpath(DATA, *rest)


def project_of(path):
    """The project folder whose data folder holds this file, or None."""
    return next((folder.parent for folder in Path(path).parents if folder.name == DATA), None)


def recipe(project_dir, stored, splits):
    """The recipe of a trained model with the rows of ``splits`` only, their files named where they lie now, the truth
    masks of a segmentation and what is kept beside each file (its digest, its rotated boxes) included.

    Every file is looked for before any is opened: one that is missing ends the evaluation before it starts."""
    root = (Path(project_dir) / DATA).resolve()
    names = {}

    def place(name):
        path = present(project_dir, name)
        if path is None or not path.is_file() or not path.resolve().is_relative_to(root):
            error = MissingPicture("학습에 사용한 사진 파일이 이 프로젝트에 없어 평가를 시작하지 않았습니다: "
                                   + os.fspath(name).replace(os.sep, "/").split("/")[-1] + ". 다시 학습하십시오.")
            error.inputs = (path,) if path and path.resolve().is_relative_to(root) else ()
            raise error
        names[name] = str(path)
        return names[name]

    pictures = 2 if stored.get("task") == "segmentation" else 1
    rows = [[*map(place, row[:pictures]), *row[pictures:]] for row in stored["rows"] if row[2] in splits]
    beside = {key: {names[name]: value for name, value in stored[key].items() if name in names}
              for key in ("snapshotDigests", "orientedLabels") if isinstance(stored.get(key), dict)}
    return dict(stored, rows=rows, **beside)
