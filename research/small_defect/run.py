"""Run one registered reading method on one cell of a server-local COCO fold."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
from time import perf_counter

import numpy as np
import torch
from torch.nn.functional import pad

from scripts.research.small_head.data import Photos, area_results, normalize, tensor
from scripts.research.small_head.model import features, proposals
from scripts.research.small_head.run import Detector, checkpoint, train

from .multires import merge, resize, resolutions
from .paired import compare
from .public_store import digest


class LargerPhotoDetector(Detector):
    def read(self, image, length):
        resized, scale = resize(image, length)
        width, height = resized.size
        pixels = tensor(resized, (0, 0, width, height), tiled=True)
        with torch.autocast("cuda", dtype=torch.bfloat16):
            fmap = features(self.net, normalize(pixels.unsqueeze(0).cuda())).half()
        result, = proposals(self.run_head(fmap), width, height)
        result[:, :4] /= scale
        return result

    @torch.no_grad()
    def predict(self, photos, i, cache):
        return self.read(photos.open(i), 1536).cpu().tolist()


class MultiResolutionPhotos(Photos):
    def __init__(self, store, seed, budget):
        super().__init__(store, "train", seed, budget)
        self.lengths = resolutions(seed)

    def train_window(self, i, tiled, rng):
        return (*super().train_window(i, tiled, rng), next(self.lengths))

    def view_target(self, i, window, tiled):
        *view, length = window
        return [[v * length / 1024 for v in box[:4]] + [box[4]]
                for box in super().view_target(i, view, tiled)]


class PublicDetector(Detector):
    def training_pixels(self, photos, i, view):
        return tensor(photos.open(i), view, self.tiles)

    def maps(self, photos, requests, cache=True, opened=None):
        if opened is not None:
            return super().maps(photos, requests, cache, opened)
        images = [self.training_pixels(photos, i, view) for i, view in requests]
        width = max(value.shape[-1] for value in images)
        height = max(value.shape[-2] for value in images)
        batch = torch.stack([
            pad(value, (0, width - value.shape[-1], 0, height - value.shape[-2]))
            for value in images
        ]).cuda()
        with torch.autocast("cuda", dtype=torch.bfloat16):
            return features(self.net, normalize(batch)).half()


class MergedDetector(LargerPhotoDetector, PublicDetector):
    def training_pixels(self, photos, i, view):
        image, _ = resize(photos.open(i), view[-1])
        return tensor(image, (0, 0, *image.size), tiled=True)

    @torch.no_grad()
    def predict(self, photos, i, cache):
        image = photos.open(i)
        return merge(self.read(image, 1024), self.read(image, 1536)).cpu().tolist()


def write_json(path, data):
    temporary = path.with_suffix(".partial")
    temporary.write_text(json.dumps(data, indent=2), encoding="utf-8")
    temporary.replace(path)


def run(args):
    if torch.cuda.device_count() != 1:
        raise ValueError("Expose exactly one idle GPU before running")
    torch.manual_seed(args.seed)
    torch.set_num_threads(2)
    args.arm = "H3"
    args.tiles = args.method == "B"
    cell = f"H3-{args.seed}-{args.budget}"
    key = f"{args.method}-{cell}"
    directory = args.root / args.method / cell
    directory.mkdir(parents=True, exist_ok=True)
    can_train = args.tiles or args.fit_baseline or args.method == "T"
    weight_path = (directory / "detector.pt" if can_train
                   else args.baseline / cell / "detector.pt")
    frozen = None
    if args.release:
        path = str(args.release)
        committed = subprocess.check_output(["git", "show", f"HEAD:{path}"])
        if args.release.read_bytes() != committed:
            raise ValueError("The trial release must match the committed file")
        frozen = json.loads(committed)[key]

    checkpoint_hash = None
    if weight_path.exists():
        checkpoint_hash = digest(weight_path)
    if frozen and (frozen["sha256"] != checkpoint_hash or frozen["method"] != args.method):
        raise ValueError("Checkpoint or method does not match the release")
    if checkpoint_hash is None and (frozen or not can_train):
        raise ValueError("Missing required checkpoint")

    training = (MultiResolutionPhotos(args.store, args.seed, args.budget)
                if args.method == "T" else Photos(args.store, "train", args.seed, args.budget))
    factory = {"D": LargerPhotoDetector, "M": MergedDetector, "T": MergedDetector}.get(
        args.method, PublicDetector if args.public else Detector,
    )
    model = factory(args, len(training.classes))
    if checkpoint_hash is None:
        stats = train(args, model, training)
        temporary = weight_path.with_suffix(".partial")
        torch.save(checkpoint(model), temporary)
        write_json(directory / "train.json", stats)
        temporary.replace(weight_path)
        checkpoint_hash = digest(weight_path)
    else:
        weights = torch.load(weight_path, weights_only=True)
        model.head.load_state_dict(weights["head"])
        with torch.no_grad():
            for name, value in weights["adapters"].items():
                model.net.get_parameter(name).copy_(value)
        del weights

    fold = "test" if frozen else "val"
    if frozen:
        (directory / "test-opened").touch(exist_ok=False)
    photos = Photos(args.store, fold)
    model.head.eval()
    torch.cuda.synchronize()
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    rows, times = [], []
    for i in photos.ids:
        start = perf_counter()
        predictions = model.predict(photos, i, cache=False)
        torch.cuda.synchronize()
        times.append(perf_counter() - start)
        rows.append((predictions, photos.boxes[i]))
    threshold = (frozen["threshold"] if frozen else
                 min(max((p[-1] for p in preds), default=0) for preds, truth in rows if truth))
    links = directory / "test-hits.json" if frozen else None
    result = area_results(rows, threshold, links)
    result.update(
        threshold=threshold, method=args.method, sha256=checkpoint_hash,
        seconds_p50=float(np.median(times[1:])),
        seconds_p95=float(np.percentile(times[1:], 95)),
        peak_reserved_bytes=torch.cuda.max_memory_reserved(),
    )
    if frozen:
        state = []
        hits_by_photo = json.loads(links.read_text(encoding="utf-8"))
        for i, (preds, truth), hits in zip(photos.ids, rows, hits_by_photo, strict=True):
            identity = hashlib.sha256(json.dumps([i, truth]).encode()).hexdigest()
            alarm = any(p[-1] >= threshold for p in preds)
            small = [(r-x)*(b-y) < 128**2 for x, y, r, b, _ in truth]
            hit = set(hits)
            state.append([identity, alarm, [j in hit for j in range(len(truth))], small])
        if args.method != "A":
            base = args.root / "A" / cell / "test-pairs.json"
            result["paired"] = compare(json.loads(base.read_text(encoding="utf-8")), state)
        write_json(directory / "test-pairs.json", state)
        if args.public:
            groups = json.loads((args.store / "test-groups.json").read_text(encoding="utf-8"))
            result["groups"] = {
                group: area_results(
                    [row for i, row in zip(photos.ids, rows, strict=True) if groups[str(i)] == group],
                    threshold,
                )
                for group in sorted(set(groups.values()))
            }
    write_json(directory / f"{fold}.json", result)
    print(key, fold, result["area"], result["counts"], flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("store", "root", "weights", "baseline"):
        parser.add_argument(name, type=Path)
    parser.add_argument("method", choices=("A", "B", "D", "M", "T"))
    parser.add_argument("budget", type=int)
    parser.add_argument("seed", type=int, choices=(41, 42, 43))
    parser.add_argument("--release", type=Path)
    parser.add_argument("--public", action="store_true")
    parser.add_argument("--fit-baseline", action="store_true")
    args = parser.parse_args()
    if args.fit_baseline and (not args.public or args.method != "A" or args.release):
        parser.error("Fit a new baseline only for public validation")
    run(args)


if __name__ == "__main__":
    main()
