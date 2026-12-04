"""SAM 2.1 Tiny image prompts. Cache identity includes the source bytes and crop."""

from collections import OrderedDict
from pathlib import Path
import hashlib
import threading
import tempfile
import os

import numpy as np
from PIL import Image

REVISION = "aa11669045f8d82c74e46f8f77c9b56792c90ebb"
HASHES = {
    "encoder": "667384d1e686de6828b841ac8a24db0fafa2b3452494225f82eeedac56141230",
    "decoder": "c40f5aa7d37b681cd500481a85d44839fd81c93dce1e86271a2c866470d22105",
}


def fixed_encoder(path):
    """Materialize the pinned encoder's positional tile for its fixed input size."""
    import onnx
    from onnx import numpy_helper

    model = onnx.load(path)
    graph = model.graph
    initializers = {tensor.name: tensor for tensor in graph.initializer}
    window = numpy_helper.to_array(initializers["model.image_encoder.trunk.pos_embed_window"])
    resized = numpy_helper.to_array(initializers["onnx::Resize_3625"])
    tile = next(node for node in graph.node if node.name == "/image_encoder/trunk/Tile")
    # With the fixed 1024×1024 input, the 8×8 window repeats 32×32 times.
    # The exported If/Tile path reads different values across cold ORT sessions.
    repeats = tuple(int(size) // dim for size, dim in zip(resized, window.shape, strict=True))
    graph.initializer.append(numpy_helper.from_array(np.tile(window, repeats), tile.output[0]))
    graph.node.remove(tile)
    return model.SerializeToString()


def finite(values):
    return all(np.isfinite(value).all() for value in values)


class Segmenter:
    def __init__(self, root, gpu=False):
        import onnxruntime as ort

        options = ort.SessionOptions()
        options.intra_op_num_threads = 4
        providers = (
            ["CUDAExecutionProvider", "CPUExecutionProvider"]
            if gpu
            else ["CPUExecutionProvider"]
        )
        self.sessions = {}
        for part, digest in HASHES.items():
            path = Path(root) / f"sam2.1_hiera_tiny.{part}.onnx"
            with path.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                    raise ValueError("가중치 체크섬 오류")
            source = fixed_encoder(path) if part == "encoder" else str(path)
            session = ort.InferenceSession(source, options, providers=providers)
            if gpu and session.get_providers()[0] != providers[0]:
                raise RuntimeError("CUDA 실행 공급자를 불러올 수 없습니다.")
            self.sessions[part] = session
        self.cache = OrderedDict()
        self.lock = threading.RLock()
        self.disk = None
        if os.getenv("MODU_SMARTLABEL_CACHE"):
            self.disk = Path(os.environ["MODU_SMARTLABEL_CACHE"]) / (REVISION + "-positional-tile-v1")
            self.disk.mkdir(mode=0o700, parents=True, exist_ok=True)

    def disk_entry(self, key, crop):
        name = hashlib.sha256(repr((key, crop)).encode()).hexdigest()
        return self.disk / (name + ".npz") if self.disk else None

    def remember(self, identity, values):
        self.cache[identity] = values
        if len(self.cache) > 16:
            self.cache.popitem(last=False)

    def cached(self, key, crop=None):
        identity = key, crop
        with self.lock:
            if identity in self.cache:
                self.cache.move_to_end(identity)
                return self.cache[identity]
            file = self.disk_entry(key, crop)
            if file and file.exists():
                try:
                    with np.load(file, allow_pickle=False) as archive:
                        values = {name: archive[name] for name in archive.files}
                    if not finite(values.values()):
                        raise ValueError("Non-finite cached SAM embedding")
                    file.touch()
                    self.remember(identity, values)
                    return values
                except (ValueError, OSError, EOFError):
                    file.unlink(missing_ok=True)
            return None

    def embedding(self, key, image, crop=None):
        with self.lock:
            identity = (key, crop)
            if self.cached(key, crop) is None:
                view = image.crop(crop) if crop else image
                rgb = view.resize((1024, 1024), Image.Resampling.BILINEAR).convert(
                    "RGB"
                )
                tensor = np.asarray(rgb, dtype=np.float32) / 255
                tensor -= np.array([0.485, 0.456, 0.406], dtype=np.float32)
                tensor /= np.array([0.229, 0.224, 0.225], dtype=np.float32)
                session = self.sessions["encoder"]
                values = session.run(None, {"image": tensor.transpose(2, 0, 1)[None]})
                if not finite(values):
                    raise RuntimeError("Non-finite SAM encoder output")
                features = dict(
                    zip([o.name for o in session.get_outputs()], values, strict=True)
                )
                self.remember(identity, features)
                file = self.disk_entry(key, crop)
                if file:
                    with tempfile.NamedTemporaryFile(
                        dir=self.disk, delete=False
                    ) as tmp:
                        try:
                            np.savez(tmp, **features)
                            tmp.flush()
                            os.replace(tmp.name, file)
                        finally:
                            Path(tmp.name).unlink(missing_ok=True)
                    for expired in sorted(
                        self.disk.glob("*.npz"),
                        key=lambda p: p.stat().st_mtime_ns,
                        reverse=True,
                    )[64:]:
                        expired.unlink(missing_ok=True)
            self.cache.move_to_end(identity)
            return self.cache[identity]

    def predict(self, embedding, size, coords, labels, previous=None):
        points = np.array(coords, dtype=np.float32).reshape(1, -1, 2)
        points *= 1024 / np.array(size)
        mask = np.zeros((1, 1, 256, 256), dtype=np.float32)
        if previous is not None:
            mask[0, 0] = np.where(
                np.asarray(previous.resize((256, 256), Image.Resampling.NEAREST)),
                8.0,
                -8.0,
            )
        with self.lock:
            masks, scores = self.sessions["decoder"].run(
                None,
                {
                    **embedding,
                    "point_coords": points,
                    "point_labels": np.array([labels], np.float32),
                    "mask_input": mask,
                    "has_mask_input": np.array([previous is not None], np.float32),
                },
            )
        if not finite((masks, scores)):
            raise RuntimeError("Non-finite SAM decoder output")
        index = int(scores[0].argmax())
        logits = Image.fromarray(masks[0, index]).resize(
            size, Image.Resampling.BILINEAR
        )
        return np.asarray(logits) > 0, float(scores[0, index])
