"""Exact class-activation maps for classifiers whose last step is a linear head over pooled feature maps.

The fast classifier keeps a pretrained backbone frozen and learns only a linear head over regional
average and maximum pools of its feature maps:

    logit_c = b_c + sum_k sum_q W[c, k, q] * pool_q(F_k)

where ``pool_q`` is the average or the maximum over one non-overlapping cell ``q`` of feature map ``F_k``.
Putting every pooled value back on the positions it came from gives, for each class, a map whose sum
plus the bias is the logit itself. This is class activation mapping (Zhou et al., 2016) generalised to
regional and maximum pooling. On a convolutional backbone the positions are feature-map cells. On a
vision transformer they are patch tokens, and each position's value is the patch token's dot product
with the head's class direction (patch similarity).

The map is read from the stored ONNX graph. Nothing is retrained and no gradient is needed. Every map is
checked against the model's own logits; a graph that does not decompose exactly gives no map.
"""
from dataclasses import dataclass
import math
import threading

import numpy as np

from .model_files import contents

POOLS = {"AveragePool": "avg", "MaxPool": "max", "GlobalAveragePool": "avg", "GlobalMaxPool": "max"}
# Budget in scalar values, including retained class maps and temporary arrays.
MAX_FEATURE_VALUES = 16 * 1024 * 1024
MAX_CLASSES = 256


class Unsupported(ValueError):
    """The graph is not a linear head over non-overlapping pools, or its decomposition did not add up."""


@dataclass(frozen=True)
class Segment:
    feature: str
    pool: str
    kernel: tuple[int, int] | None


@dataclass(frozen=True)
class Head:
    logits: str
    weight: np.ndarray
    bias: np.ndarray
    segments: tuple[Segment, ...]


def _attributes(node):
    from onnx import helper
    return {a.name: helper.get_attribute_value(a) for a in node.attribute}


def head(model):
    """The linear head and its pooled inputs, or Unsupported."""
    from onnx import numpy_helper
    graph = model.graph
    if len(graph.output) != 1:
        raise Unsupported("one logits output expected")
    producers = {name: node for node in graph.node for name in node.output}
    initializers = {item.name: item for item in graph.initializer}
    gemm = producers.get(graph.output[0].name)
    if gemm is None or gemm.op_type != "Gemm" or len(gemm.input) < 2:
        raise Unsupported("the logits are not a linear head")
    options = _attributes(gemm)
    if (options.get("transA", 0) != 0 or options.get("transB", 0) != 1
            or options.get("alpha", 1.0) != 1.0 or options.get("beta", 1.0) != 1.0):
        raise Unsupported("unexpected linear head layout")
    if gemm.input[1] not in initializers:
        raise Unsupported("the head weights are not stored")
    if math.prod(initializers[gemm.input[1]].dims) > MAX_FEATURE_VALUES:
        raise Unsupported("head exceeds the memory bound")
    weight = numpy_helper.to_array(initializers[gemm.input[1]]).astype(np.float64)
    if weight.ndim != 2 or not 2 <= weight.shape[0] <= MAX_CLASSES:
        raise Unsupported("unexpected head weights")
    if len(gemm.input) > 2 and gemm.input[2]:
        if gemm.input[2] not in initializers:
            raise Unsupported("the head bias is not stored")
        bias = numpy_helper.to_array(initializers[gemm.input[2]]).astype(np.float64).reshape(-1)
    else:
        bias = np.zeros(weight.shape[0])
    if bias.shape != (weight.shape[0],):
        raise Unsupported("unexpected head bias")
    source = producers.get(gemm.input[0])
    if source is not None and source.op_type == "Concat":
        if _attributes(source).get("axis") != 1:
            raise Unsupported("features are not joined along channels")
        parts = list(source.input)
    else:
        parts = [gemm.input[0]]
    segments = []
    for name in parts:
        flatten = producers.get(name)
        if flatten is None or flatten.op_type != "Flatten" or _attributes(flatten).get("axis", 1) != 1:
            raise Unsupported("a head input is not a flattened pool")
        pool = producers.get(flatten.input[0])
        if pool is None or pool.op_type not in POOLS:
            raise Unsupported("a head input is not pooled")
        kernel = None
        if not pool.op_type.startswith("Global"):
            options = _attributes(pool)
            kernel = tuple(options.get("kernel_shape", ()))
            if (len(kernel) != 2 or tuple(options.get("strides", kernel)) != kernel
                    or any(options.get("pads", [0, 0, 0, 0])) or options.get("ceil_mode", 0)
                    or any(d != 1 for d in options.get("dilations", [1, 1]))
                    or options.get("auto_pad", b"NOTSET") not in (b"NOTSET", "NOTSET")):
                raise Unsupported("pools must tile the feature map without overlap")
        segments.append(Segment(pool.input[0], POOLS[pool.op_type], kernel))
    return Head(graph.output[0].name, weight, bias, tuple(segments))


def _segment_maps(weight, segment, feature):
    """(classes, H, W) contributions of one pooled feature map; their sum is this segment's share of every logit."""
    if feature.ndim != 4 or feature.shape[0] != 1:
        raise Unsupported("unexpected feature map")
    values = feature[0].astype(np.float64)
    channels, height, width = values.shape
    kh, kw = segment.kernel or (height, width)
    if kh <= 0 or kw <= 0 or height % kh or width % kw:
        raise Unsupported("pools do not tile the feature map")
    rows, cols = height // kh, width // kw
    if weight.shape[1] != channels * rows * cols:
        raise Unsupported("head width does not match the features")
    w = weight.reshape(-1, channels, rows, cols)
    cells = values.reshape(channels, rows, kh, cols, kw)
    if segment.pool == "avg":
        maps = np.einsum("nkij,kiyjx->niyjx", w, cells, optimize=True) / (kh * kw)
    else:
        flat = cells.transpose(0, 1, 3, 2, 4).reshape(channels, rows, cols, kh * kw)
        picked = np.zeros_like(flat)
        index = flat.argmax(axis=-1)[..., None]
        np.put_along_axis(picked, index, np.take_along_axis(flat, index, axis=-1), axis=-1)
        picked = picked.reshape(channels, rows, cols, kh, kw)
        maps = np.einsum("nkij,kijyx->niyjx", w, picked, optimize=True)
    return maps.reshape(weight.shape[0], height, width)


def check_shape(shape):
    """Only batch size may be symbolic. We always submit one image."""
    if (not shape or len(shape) != 4 or (isinstance(shape[0], int) and shape[0] != 1)
            or any(not isinstance(n, int) or n <= 0 for n in shape[1:])):
        raise Unsupported("unknown feature size")
    return (1, *shape[1:])


def check_budget(model_head, shapes):
    # Include retained segments, class planes and scratch space for pooling and upsampling.
    sizes = [check_shape(shapes[s.feature]) for s in model_head.segments]
    classes = model_head.weight.shape[0]
    finest = max(s[2] for s in sizes) * max(s[3] for s in sizes)
    total = sum(4 * math.prod(s) + classes * s[2] * s[3] for s in sizes)
    if total + 4 * classes * finest > MAX_FEATURE_VALUES:
        raise Unsupported("feature and class maps exceed the memory bound")


def class_maps(model_head, features):
    """Per-class contribution maps on the finest feature grid. ``maps.sum((1, 2)) + bias`` equals the logits."""
    check_budget(model_head, {name: f.shape for name, f in features.items()})
    offset, parts = 0, []
    for segment in model_head.segments:
        feature = features[segment.feature]
        channels, height, width = feature.shape[1:]
        kh, kw = segment.kernel or (height, width)
        size = channels * (height // max(kh, 1)) * (width // max(kw, 1))
        parts.append(_segment_maps(model_head.weight[:, offset:offset + size], segment, feature))
        offset += size
    if offset != model_head.weight.shape[1]:
        raise Unsupported("head width does not match the features")
    height = max(p.shape[1] for p in parts)
    width = max(p.shape[2] for p in parts)
    combined = np.zeros((model_head.weight.shape[0], height, width))
    for part in parts:
        fy, fx = height // part.shape[1], width // part.shape[2]
        if part.shape[1] * fy != height or part.shape[2] * fx != width:
            raise Unsupported("feature grids are not nested")
        # Spread each cell's contribution evenly over the finer cells it covers: the sums stay exact.
        combined += np.repeat(np.repeat(part, fy, axis=1), fx, axis=2) / (fy * fx)
    return combined


def evidence(maps, logits, bias, target):
    """Where the photo pushed the score toward ``target`` rather than the other classes, 0..255, or None."""
    logits = np.asarray(logits, dtype=np.float64).reshape(-1)
    totals = maps.sum(axis=(1, 2)) + bias
    scale = max(1.0, float(np.abs(logits).max()))
    if not np.isfinite(maps).all() or not np.allclose(totals, logits, rtol=1e-3, atol=2e-3 * scale):
        raise Unsupported("the map does not add up to the model's logits")
    # Against the other classes weighted by how strongly the model considered them. For two classes this is the
    # logit difference itself. Weighting only the alternatives keeps a fully confident call from rounding to zero.
    others = [index for index in range(len(logits)) if index != target]
    weights = np.exp(logits[others] - logits[others].max())
    weights /= weights.sum()
    contrast = maps[target] - np.tensordot(weights, maps[others], axes=1)
    peak = float(contrast.max())
    if not np.isfinite(peak) or peak <= 0:
        return None
    return np.rint(255 * np.clip(contrast, 0, None) / peak).astype(np.uint8)


class Explainer:
    """The stored classifier with its pooled feature maps exposed as extra outputs."""

    def __init__(self, data, threads=2):
        import onnx
        import onnxruntime as ort
        from onnx import TensorProto, helper
        model = onnx.load_from_string(data)
        self.head = head(model)
        known = {o.name for o in model.graph.output}
        for name in dict.fromkeys(s.feature for s in self.head.segments):
            if name not in known:
                model.graph.output.append(helper.make_tensor_value_info(name, TensorProto.FLOAT, None))
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        options.enable_cpu_mem_arena = False
        self.session = ort.InferenceSession(model.SerializeToString(), options,
                                            providers=["CPUExecutionProvider"])
        self.input = self.session.get_inputs()[0].name
        self.outputs = [self.head.logits, *dict.fromkeys(s.feature for s in self.head.segments)]

    def run(self, pixels, run_options=None):
        check_budget(self.head, {o.name: o.shape for o in self.session.get_outputs()})
        values = self.session.run(self.outputs, {self.input: pixels}, run_options)
        return values[0][0], dict(zip(self.outputs[1:], values[1:]))

    def explain(self, pixels, target=None, run_options=None):
        """(class index, uint8 map or None) for one normalised NCHW photo."""
        logits, features = self.run(pixels, run_options)
        index = int(np.argmax(logits)) if target is None else target
        maps = class_maps(self.head, features)
        return index, evidence(maps, logits, self.head.bias, index)


MAX_GRAPH = 512 * 1024 ** 2
_explainers = {}
_explainers_guard = threading.Lock()


def prepared(digest):
    """Whether the graph with this digest is ready, so that its file need not be read again."""
    with _explainers_guard:
        return digest in _explainers


def explainer(path, *, held=None):
    """One prepared graph per stored model file, at most two held at a time.

    ``held`` is (bytes or None, digest) of a graph the caller has read: the file is not opened then."""
    if held is None and (path.is_symlink() or path.stat().st_size > MAX_GRAPH):
        raise Unsupported("invalid explanation graph")
    data, key = held or contents(path)
    if data is not None and len(data) > MAX_GRAPH:
        raise Unsupported("invalid explanation graph")
    with _explainers_guard:
        found = _explainers.get(key)
    if isinstance(found, str):
        raise Unsupported(found)
    if found is not None:
        return found
    if data is None:
        data, digest = contents(path)  # another model took the prepared place meanwhile
        if digest != key:
            raise Unsupported("classifier changed while reading")
    try:
        built = Explainer(data)
    except Unsupported as exc:
        built = str(exc)
    with _explainers_guard:
        while len(_explainers) >= 2:
            _explainers.pop(next(iter(_explainers)))
        _explainers[key] = built
    if isinstance(built, str):
        raise Unsupported(built)
    return built
