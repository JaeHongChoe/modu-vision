"""Bind portable enhancement to a model-owned, hash-checked ONNX artifact."""

from functools import cached_property

from PIL import Image, ImageOps

from . import enhancement_portable
from .enhancement_assets import sha256
from .model_files import failed

LEARNED = {"realesrnet", "restoration"}


class Processor:
    def __init__(self, recipe, graph=None, *, display=False):
        self.recipe = recipe
        self.graph = graph
        self.display = display

    @cached_property
    def session(self):
        if self.recipe["method"] not in LEARNED:
            return None
        if self.graph is None or self.graph.is_symlink() or not self.graph.is_file():
            raise ValueError("화질 개선 모델 파일을 찾을 수 없습니다.")
        if sha256(self.graph) != self.recipe.get("graphSha256"):
            raise ValueError("화질 개선 모델 파일이 학습 때와 다릅니다.")
        import onnxruntime as ort
        from .inspection_session import session

        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        if self.display:
            return ort.InferenceSession(str(self.graph), options, providers=["CPUExecutionProvider"])
        return session(self.graph, options)

    def __call__(self, image):
        enhancement_portable.check_size(image.height, image.width, self.recipe["scale"])
        rgb = ImageOps.exif_transpose(image).convert("RGB")
        return Image.fromarray(enhancement_portable.apply(rgb, self.recipe, self.session))


def for_model(root, meta):
    recipe = meta.get("enhancement")
    return Processor(recipe, root / "enhancement.onnx") if recipe else None


def from_files(files, meta):
    """``for_model`` for a model whose bytes are held: the session is open when this returns."""
    recipe = meta.get("enhancement")
    if not recipe:
        return None
    processor = Processor(recipe, files.root / "enhancement.onnx")
    if recipe["method"] not in LEARNED:
        processor.session = None
    elif files.digests.get("enhancement.onnx") != recipe.get("graphSha256"):
        processor.session = failed(ValueError("화질 개선 모델 파일이 학습 때와 다릅니다."))
    else:
        import onnxruntime as ort
        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        processor.session = files.session("enhancement.onnx", options)
    return processor
