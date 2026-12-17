"""Index extracted images, write available annotations, and verify decode samples."""

import argparse
from collections import Counter, defaultdict
import csv
import fcntl
from functools import lru_cache
import json
from pathlib import Path
import random
import re
from xml.etree import ElementTree

from PIL import Image, ImageOps

from collect import datasets, digest, write_json


IMAGE_EXTENSIONS = {".bmp", ".gif", ".jpeg", ".jpg", ".png", ".pgm", ".ppm", ".tif", ".tiff", ".webp"}
MASK_DIRS = {"annotations", "ground_truth", "ground truth", "gt", "label", "labels",
             "mask", "masks", "mask_images", "semantic maps", "demo", "book"}
SPLITS = {"train": "train", "test": "test", "valid": "validation", "val": "validation",
          "validation": "validation", "training": "train", "testing": "test", "treino": "train", "teste": "test",
          "test_public": "test_public", "test_private": "test_private", "train_primesense": "train"}
AITEX_CLASSES = {
    "002": "Broken end", "006": "Broken yarn", "010": "Broken pick",
    "016": "Weft curling", "019": "Fuzzyball", "022": "Cut selvage",
    "023": "Crease", "025": "Warp ball", "027": "Knots",
    "029": "Contamination", "030": "Nep", "036": "Weft crack",
}
GOODSAD_CATEGORIES = {
    "cigarette_box", "drink_bottle", "drink_can", "food_bottle", "food_box", "food_package",
}
FIELDS = (
    "dataset_id", "relative_path", "width", "height", "mode", "bytes", "sha256",
    "perceptual_hash", "licence_class", "label_type", "catalogue_label_type", "split", "canonical_path",
    "source_variant", "duplicate_kind", "duplicate_match_path", "hamming_distance", "decode_error",
    "domain", "tier", "sampling_cap_required", "has_box", "has_mask", "first_pass_exact_path",
)
DOMAINS = {
    "bdfd9": "textile", "chenille-yarn": "textile", "defectdet-pcb": "printed circuit boards",
    "fabrid": "textile", "mendeley-fabric-defect": "textile", "raw-fabrid": "textile",
    "vina-embroidery": "textile", "fab-il": "textile", "coindefect6k": "metal coins",
    "m2-screw": "metal screws", "lusitano-v2": "textile", "visuceram": "ceramic",
    "3cad": "manufactured electronics parts", "ad3-viaduct": "mixed industrial products",
    "aitex": "textile", "bsdata": "manufactured parts", "btad": "manufactured parts",
    "cad-sd": "metal screws", "ceramic-mendeley": "ceramic", "crack500": "pavement",
    "dagm": "synthetic texture", "eyecandies": "synthetic confectionery",
    "fruit-spoiled": "produce", "gc10-det": "steel", "goodsad": "packaged goods",
    "itdd": "textile", "leather-mendeley": "leather", "magnetic-tile": "magnetic ceramic",
    "mulsen-ad": "multi-sensor industrial", "nanotwice": "SEM nanofibres",
    "neu-det": "steel", "neu-seg": "steel", "ozgenel-concrete": "concrete",
    "pad-pv": "photovoltaic", "pvmd": "photovoltaic", "pcb-ind": "printed circuit boards",
    "sdnet2018": "concrete",
    "swrd": "weld radiography", "tilda": "textile", "vegnet": "produce",
    "wood-sawn": "sawn wood",
}


def fingerprint(image):
    gray = image.convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    pixels = gray.tobytes()
    code = 0
    for y in range(8):
        for x in range(8):
            offset = y * 9 + x
            code = (code << 1) | (pixels[offset] > pixels[offset + 1])
    return code


class Duplicates:
    """Four 16-bit buckets find all matches within three changed bits."""

    def __init__(self, cross_dataset=True):
        self.exact = {}
        self.buckets = defaultdict(list) if cross_dataset else None

    def match(self, row, graphic, thumbnail, remember=True):
        sha = row["sha256"]
        dataset = row["dataset_id"]
        path = row["relative_path"]
        if sha in self.exact:
            canonical, original = self.exact[sha]
            return canonical, "exact", original, 0
        candidates = {}
        if self.buckets is not None and graphic is not None and 8 <= graphic.bit_count() <= 56:
            ratio = row["width"] / row["height"]
            keys = [(i, (graphic >> (16 * i)) & 65535) for i in range(4)]
            for key in keys:
                for other, other_hash, other_path, other_ratio, other_thumbnail in self.buckets[key]:
                    if other == dataset or abs(other_ratio / ratio - 1) > 0.02:
                        continue
                    distance = (other_hash ^ graphic).bit_count()
                    if distance <= 3 and sum(
                        abs(a - b) for a, b in zip(thumbnail, other_thumbnail)
                    ) <= 5 * len(thumbnail):
                        candidates[other_path] = distance
            if candidates:
                nearest = min(candidates, key=lambda path: (candidates[path], path))
                if remember:
                    self.exact[sha] = path, path
                return nearest, "near_candidate", nearest, candidates[nearest]
            if remember:
                for key in keys:
                    self.buckets[key].append((dataset, graphic, path, ratio, thumbnail))
        if remember:
            self.exact[sha] = path, path
        return path, "", "", ""


def coco_annotations(paths):
    annotations = defaultdict(dict)
    for path in paths:
        if path.suffix.lower() != ".json" or path.stat().st_size > 100 * 1024**2:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (ValueError, UnicodeError):
            continue
        if not isinstance(data, dict) or not {"images", "categories", "annotations"} <= data.keys():
            continue
        names = {category["id"]: category["name"] for category in data["categories"]}
        by_image = defaultdict(list)
        for annotation in data["annotations"]:
            item = {"class": names[annotation["category_id"]]}
            if "bbox" in annotation:
                item["box_xywh"] = annotation["bbox"]
            segments = annotation.get("segmentation")
            if isinstance(segments, list):
                item["polygons_xy"] = [list(zip(segment[::2], segment[1::2])) for segment in segments]
            if isinstance(segments, dict):
                item["unconverted"] = "COCO RLE"
            by_image[annotation["image_id"]].append(item)
        for image in data["images"]:
            scope = path.parent
            if ((scope.name == "annotations" and scope.parent.name == "COCO")
                    or (scope.name == "annotation" and scope.parent.name == "DefectDet")):
                scope = scope.parent
            annotations[scope][image["file_name"]] = by_image[image["id"]]
    return annotations


@lru_cache(maxsize=32)
def dagm_labels(table):
    if not table.is_file():
        return {}
    labels = {}
    for line in table.read_text(encoding="utf-8-sig").splitlines():
        fields = line.split("\t")
        if len(fields) >= 5 and fields[1] in {"0", "1"}:
            labels[fields[2].casefold()] = fields[1] == "1", fields[4]
    return labels


def yolo_objects(labels, names, width, height):
    objects = []
    for line in labels.read_text(encoding="utf-8").splitlines():
        category, *values = line.split()
        points = list(map(float, values))
        item = {"class": names[int(category)]}
        if len(points) == 4:
            x, y, w, h = points
            item["box_xywh"] = [(x - w / 2) * width, (y - h / 2) * height,
                                w * width, h * height]
        elif len(points) >= 6 and len(points) % 2 == 0:
            item["polygons_xy"] = [[(x * width, y * height)
                                    for x, y in zip(points[::2], points[1::2])]]
        else:
            item["unconverted"] = "Unrecognized YOLO record"
        objects.append(item)
    return objects


@lru_cache(maxsize=8)
def image_classes(metadata):
    data = json.loads(metadata.read_text(encoding="utf-8"))
    return {entry["image_filepath"]: entry["anomaly_class"] for entry in data.values()}


@lru_cache(maxsize=32)
def bop_scene_objects(metadata):
    if not metadata.is_file():
        return {}
    return json.loads(metadata.read_text(encoding="utf-8"))


def ceramic_substrate_annotation(path, width, height):
    metadata = path.parents[2] / "lables" / "json" / path.parent.name / f"{path.stem}.json"
    if not metadata.is_file():
        return "", [], "", 1
    data = json.loads(metadata.read_text(encoding="utf-8"))
    if (data["imageWidth"], data["imageHeight"]) != (width, height):
        raise ValueError("Annotation dimensions differ from the image")
    objects = []
    for shape in data["shapes"]:
        item = {"class": shape["label"]}
        if shape["shape_type"] != "rectangle":
            item["unconverted"] = shape["shape_type"]
        else:
            x, y = zip(*shape["points"], strict=True)
            left, top = max(0, min(x)), max(0, min(y))
            right, bottom = min(width, max(x)), min(height, max(y))
            if left < right and top < bottom:
                item["box_xywh"] = [left, top, right - left, bottom - top]
            else:
                item["unconverted"] = "Rectangle outside the image"
        objects.append(item)
    return "labelme", objects, "", sum("unconverted" in item for item in objects)


def annotation(path, dataset_root, width, height, coco):
    dataset_id = dataset_root.name
    relative = path.relative_to(dataset_root)
    if dataset_id == "mendeley-ceramic-substrates":
        return ceramic_substrate_annotation(path, width, height)
    if dataset_id == "t-less-bop":
        metadata = path.parent.parent / "scene_gt.json"
        instances = bop_scene_objects(metadata).get(str(int(path.stem)), [])
        classes = {instance["obj_id"] for instance in instances}
        if len(classes) == 1:
            return "image_class", [], str(classes.pop()), 0
        return "", [], "", 1
    if dataset_id == "raptormaps-infrared-solar":
        release = path.parent.parent
        metadata = release / "module_metadata.json"
        if metadata.is_file():
            image_class = image_classes(metadata).get(path.relative_to(release).as_posix())
            if image_class:
                return "image_class", [], image_class, 0
        return "", [], "", 1
    if dataset_id == "riawelc":
        category = next((part for part in reversed(relative.parts[:-1])
                         if re.fullmatch(r"(?:Difetto[1-4]|NoDifetto|LP|PO|CR|ND)", part)), "")
        return ("image_class", [], category, 0) if category else ("", [], "", 1)
    if dataset_id == "lusitano-v2":
        split = re.fullmatch(r"LUSITANOv2_images_(train|val|test)\.tar\.zst", relative.parts[0])
        if split:
            label = dataset_root / "LUSITANOv2_labels.tar.zst" / "labels" / split[1] / (path.stem + ".txt")
            if label.is_file():
                objects = yolo_objects(label, ["defect"], width, height)
                return "yolo", objects, "defect" if objects else "normal", 0
            return "", [], "", 1
    if dataset_id == "visuceram" and "images" in relative.parts[:-1]:
        parts = list(relative.parts)
        parts[parts.index("images")] = "labels"
        label = dataset_root.joinpath(*parts).with_suffix(".txt")
        if label.is_file():
            names = ["body_crack", "crawling", "glaze_crack", "no_defect", "pinhole", "sign", "spot"]
            objects = yolo_objects(label, names, width, height)
            for item in objects:
                if box := item.get("box_xywh"):
                    x, y, w, h = box
                    if not (w > 0 and h > 0 and 0 <= x + w / 2 <= width and 0 <= y + h / 2 <= height):
                        item["source_box_xywh"] = item.pop("box_xywh")
                        item["unconverted"] = "Invalid source box"
                if item["class"] == "no_defect" and "box_xywh" in item:
                    item["non_defect_region_xywh"] = item.pop("box_xywh")
            return "yolo", objects, "", sum("unconverted" in item for item in objects)
    if dataset_id == "leather-mendeley" and len(relative.parts) >= 4:
        return "image_class", [], path.parent.name, 0
    if dataset_id == "cad-sd" and re.match(r"[0-4]_", path.parent.name):
        return "image_class", [], path.parent.name[2:], 0
    if dataset_id == "pvmd" and path.parent.name in {"Cracks", "Hotspots", "Shadings"}:
        return "image_class", [], path.parent.name, 0
    if dataset_id == "neu-det":
        label = path.parents[1] / "ANNOTATIONS" / path.with_suffix(".xml").name
        if label.is_file():
            doc = ElementTree.parse(label).getroot()
            if (int(doc.findtext("size/width")), int(doc.findtext("size/height"))) != (width, height):
                raise ValueError("VOC and source dimensions differ")
            objects = []
            for item in doc.findall("object"):
                x1 = max(0, int(item.findtext("bndbox/xmin")) - 1)
                y1 = max(0, int(item.findtext("bndbox/ymin")) - 1)
                x2 = min(width, int(item.findtext("bndbox/xmax")))
                y2 = min(height, int(item.findtext("bndbox/ymax")))
                if x2 <= x1 or y2 <= y1:
                    raise ValueError("Invalid VOC bounds")
                objects.append({"class": item.findtext("name"), "box_xywh": [
                    x1, y1, x2 - x1, y2 - y1,
                ]})
            return "voc", objects, "", 0
    if dataset_id == "sdnet2018" and re.fullmatch("[CU][DPW]", path.parent.name, re.I):
        return "image_class", [], ("cracked" if path.parent.name[0].upper() == "C" else "uncracked"), 0
    if dataset_id == "aitex":
        code = path.stem.split("_")[1].zfill(3)
        if not code.strip("0"):
            return "image_class", [], "Defect free", 0
        category = AITEX_CLASSES[code]
        directory = dataset_root / "Mask_images.7z" / "Mask_images"
        objects = []
        for mask in sorted(directory.glob(path.stem + "_mask*.png")):
            with Image.open(mask) as image:
                if image.size != (width, height):
                    objects.append({"class": category, "unconverted": "Mask dimensions differ"})
                else:
                    objects.append({"class": category, "polygons_xy": mask_polygons(image.convert("L"))})
        if objects:
            return "mask", objects, "", sum("unconverted" in item for item in objects)
        return "image_class", [], category, 1
    if dataset_id == "bsdata":
        label = path.parents[1] / "label" / (path.stem + ".json")
        if label.is_file():
            data = json.loads(label.read_text(encoding="utf-8"))
            if (data["imageWidth"], data["imageHeight"]) != (width, height):
                raise ValueError("LabelMe and source dimensions differ")
            objects = []
            for shape in data["shapes"]:
                item = {"class": shape["label"]}
                if shape["shape_type"] == "polygon":
                    item["polygons_xy"] = [shape["points"]]
                elif shape["shape_type"] == "rectangle":
                    (x1, y1), (x2, y2) = shape["points"]
                    item["box_xywh"] = [min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1)]
                else:
                    item["unconverted"] = shape["shape_type"]
                objects.append(item)
            return "labelme", objects, "", sum("unconverted" in obj for obj in objects)
    mask, category = mask_for(path, dataset_root, relative)
    if mask is not None:
        with Image.open(mask) as image:
            if image.size != (width, height):
                return "mask", [{"class": category, "unconverted": "Mask dimensions differ"}], "", 1
            grayscale = image.convert("L")
            if dataset_id == "neu-seg":
                objects = [
                    {"class": "", "source_class_id": value,
                     "polygons_xy": mask_polygons(grayscale, value)}
                    for value, count in (grayscale.getcolors(256) or []) if value and count
                ]
            else:
                objects = [{"class": category, "polygons_xy": mask_polygons(grayscale)}]
        return "mask", objects, "", 0
    for parent in path.parents:
        if parent == dataset_root.parent:
            break
        possible = (path.relative_to(parent).as_posix(), path.name)
        for key in possible:
            if key in coco.get(parent, {}):
                objects = coco[parent][key]
                return "coco", objects, "", sum("unconverted" in obj for obj in objects)
    if "images" in path.relative_to(dataset_root).parts:
        parts = list(path.relative_to(dataset_root).parts)
        parts[parts.index("images")] = "labels"
        labels = dataset_root.joinpath(*parts).with_suffix(".txt")
        if labels.is_file():
            for parent in labels.parents:
                names_file = parent / ("lab_mendeley.yaml" if dataset_id == "vina-embroidery" else "data.yaml")
                if names_file.is_file():
                    import yaml

                    config = yaml.safe_load(names_file.read_text(encoding="utf-8"))
                    names = config["names"]
                    objects = yolo_objects(labels, names, width, height)
                    if dataset_id == "bdfd9":
                        segments = labels.parent.with_name("labels_seg") / labels.name
                        if segments.is_file():
                            objects.extend(yolo_objects(segments, names, width, height))
                    return "yolo", objects, "", sum("unconverted" in obj for obj in objects)
                if parent == dataset_root:
                    break
    if path.parts[-2].lower() in {"cracked", "uncracked", "non-cracked", "positive", "negative"}:
        return "image_class", [], path.parts[-2], 0
    if path.parts[-2].lower() in {"good", "normal", "ok"}:
        return "image_class", [], path.parts[-2], 0
    if dataset_id in {"chenille-yarn", "fab-il", "coindefect6k", "m2-screw"}:
        return "image_class", [], path.parent.name, 0
    if dataset_id == "dagm" and path.parent.name.lower() in SPLITS:
        label_directory = path.parent / "Label"
        entry = dagm_labels(label_directory / "Labels.txt").get(path.name.casefold())
        if entry is None:
            return "", [], "", 1
        defective, mask_name = entry
        if not defective:
            return "image_class", [], "normal", 0
        if Path(mask_name).name != mask_name:
            raise ValueError("Invalid DAGM mask name")
        mask = label_directory / mask_name
        if not mask.is_file():
            return "image_class", [], "defect", 1
        with Image.open(mask) as image:
            if image.size != (width, height):
                raise ValueError("DAGM label dimensions differ")
            polygons = mask_polygons(image.convert("L"))
        if polygons:
            return "weak_mask", [{"class": "defect", "polygons_xy": polygons}], "defect", 0
        return "image_class", [], "defect", 1
    if dataset_id == "vegnet" and path.parent.name.endswith(("(Good)", "(Bad)")):
        return "image_class", [], path.parent.name, 0
    if dataset_id == "fruit-spoiled" and path.parent.name.startswith(("F_", "S_")):
        return "image_class", [], path.parent.name, 0
    if dataset_id == "ceramic-mendeley" and path.parent.name.lower() in ("normais", "defeituosas"):
        return "image_class", [], path.parent.name, 0
    return "", [], "", 0


def mask_for(path, dataset_root, relative):
    dataset_id = dataset_root.name
    if dataset_id == "magnetic-tile":
        mask = path.with_suffix(".png")
        return (mask if mask.is_file() else None), path.parts[-3]
    if dataset_id == "eyecandies":
        prefix = path.stem.rsplit("image_", 1)[0]
        mask = path.with_name(prefix + "mask.png")
        return (mask if mask.is_file() else None), "defect"
    if (
        dataset_id in {"btad", "ad3-viaduct", "mulsen-ad", "goodsad", "3cad", "itdd"}
        and path.parts[-3].lower() == "test"
    ):
        for mask_dir in ("ground_truth", "ground truth", "GT", "gt"):
            directory = path.parents[2] / mask_dir / path.parent.name
            for name in (
                path.stem + ".png", path.stem + "_mask.png",
                path.stem + ".bmp", path.stem + "_mask.bmp",
            ):
                if (directory / name).is_file():
                    return directory / name, path.parent.name
    if dataset_id in {"neu-seg", "nanotwice"} and "images" in relative.parts[:-1]:
        parts = list(relative.parts)
        parts[parts.index("images")] = "annotations" if dataset_id == "neu-seg" else "gt"
        if dataset_id == "nanotwice":
            parts[-1] = path.stem + "_gt.png"
        mask = dataset_root.joinpath(*parts).with_suffix(".png")
        return (mask if mask.is_file() else None), ""
    return None, ""


def mask_polygons(image, source_value=None):
    """Preserve foreground pixel edges and holes with non-overlapping rectangles."""
    lookup = [0] + [1] * 255 if source_value is None else [
        int(value == source_value) for value in range(256)
    ]
    raw = image.point(lookup).tobytes()
    active = {}
    rectangles = []
    for y in range(image.height + 1):
        row = raw[y * image.width:(y + 1) * image.width]
        current = {match.span() for match in re.finditer(b"\x01+", row)}
        for x1, x2 in sorted(active.keys() - current):
            top = active.pop((x1, x2))
            rectangles.append([[x1, top], [x2, top], [x2, y], [x1, y]])
        for span in current:
            active.setdefault(span, y)
    return rectangles


def is_image(path, dataset_root):
    parts = path.relative_to(dataset_root).parts
    if path.suffix.lower() not in IMAGE_EXTENSIONS or any(
        part.startswith(".") or part == "__MACOSX" for part in parts
    ):
        return False
    if dataset_root.name == "mendeley-ceramic-substrates":
        return path.parent.parent.name == "image"
    if dataset_root.name == "t-less-bop":
        return path.parent.name.lower() == "rgb"
    if dataset_root.name == "magnetic-tile":
        return path.suffix.lower() == ".jpg" and path.parent.name == "Imgs"
    if dataset_root.name == "bsdata":
        return path.parent.name == "data" and path.suffix.lower() == ".jpg"
    if dataset_root.name == "goodsad" and not GOODSAD_CATEGORIES.intersection(parts[:-1]):
        return False
    if dataset_root.name == "pcb-ind":
        return parts[1:3] == ("COCO", "images")
    if dataset_root.name == "wood-sawn":
        return re.fullmatch(r"Images\d+\.zip", parts[0]) is not None
    if dataset_root.name == "eyecandies":
        return re.fullmatch(r"(?:\d+_)?image_[0-5]", path.stem) is not None
    return (
        not any(part.lower() in MASK_DIRS or part.lower().startswith("mask_images")
                for part in parts[:-1])
        and not path.stem.lower().endswith(("_mask", "_label", "_gt"))
    )


def wood_annotation(path, root, dataset_root, width, height):
    boxes = (dataset_root / "Bouding_Boxes.zip" / "Bouding Boxes"
             / (path.stem + "_anno.txt"))
    mask = (dataset_root / "Semantic Maps.zip" / "Semantic Maps"
            / (path.stem + "_segm.bmp"))
    palette = root / "raw" / "wood-sawn" / "Semantic Map Specification.txt"
    objects = []
    errors = 0
    if boxes.is_file():
        for line in boxes.read_text(encoding="utf-8-sig").splitlines():
            if not line.strip():
                continue
            try:
                category, *values = line.strip().split()
                left, top, right, bottom = (float(value.replace(",", ".")) for value in values)
                if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
                    raise ValueError("Invalid normalized box")
                objects.append({"class": category, "box_xywh": [
                    left * width, top * height, (right - left) * width, (bottom - top) * height,
                ]})
            except ValueError:
                errors += 1
    if mask.is_file() and palette.is_file():
        with Image.open(mask) as image:
            if image.size != (width, height):
                errors += 1
            elif image.convert("RGB").getbbox():
                objects.append({"mask_path": mask.relative_to(root).as_posix(),
                                "palette_path": palette.relative_to(root).as_posix()})
    if objects:
        return "wood_boxes_maps", objects, "", errors
    if boxes.is_file() and not errors:
        return "image_class", [], "normal", 0
    return "", [], "", errors


def archive_paths(dataset_root, source):
    return sorted(
        path for archive in source["archives"]
        for path in (dataset_root / archive).rglob("*") if path.is_file()
    )


def holdout_matches(root, sources, reference):
    """Check a deterministic sample against a supplied reference kept outside images/."""
    matcher = Duplicates()
    reference_count = 0
    for path in sorted(reference.rglob("*")):
        if path.suffix.lower() not in IMAGE_EXTENSIONS or not path.is_file():
            continue
        with Image.open(path) as image:
            graphic = ImageOps.exif_transpose(image).convert("L")
            thumb = graphic.resize((16, 16), Image.Resampling.LANCZOS).tobytes()
            row = dict(dataset_id="holdout-reference", relative_path=f"reference/{reference_count}",
                       sha256=digest(path), width=graphic.width, height=graphic.height)
            matcher.match(row, fingerprint(graphic), thumb)
            reference_count += 1
    if not reference_count:
        raise ValueError("No image references found")
    for source in sources:
        dataset_root = root / "images" / source["dataset_id"]
        photos = [path for path in archive_paths(dataset_root, source) if is_image(path, dataset_root)]
        for path in random.Random(source["dataset_id"]).sample(photos, min(200, len(photos))):
            try:
                with Image.open(path) as image:
                    graphic = ImageOps.exif_transpose(image).convert("L")
                    thumb = graphic.resize((16, 16), Image.Resampling.LANCZOS).tobytes()
                    row = dict(dataset_id=source["dataset_id"], relative_path=path.relative_to(root).as_posix(),
                               sha256=digest(path), width=graphic.width, height=graphic.height)
                    _, kind, match_path, _ = matcher.match(row, fingerprint(graphic), thumb, remember=False)
            except (OSError, ValueError, Image.DecompressionBombError):
                continue
            if kind and match_path.startswith("reference/"):
                yield source["dataset_id"]
                break


def index_dataset(root, source, writer, duplicates, labels, baseline):
    dataset_id = source["dataset_id"]
    dataset_root = root / "images" / dataset_id
    paths = archive_paths(dataset_root, source)
    photos = [path for path in paths if is_image(path, dataset_root)]
    if dataset_id == "ceramic-mendeley":
        photos.sort(key=lambda path: ("amostra_processada" in path.parts, path))
    sample = set(random.Random(dataset_id).sample(photos, min(200, len(photos))))
    coco = coco_annotations(paths)
    report = Counter(images=len(photos), extracted_files=len(paths), sample_target=len(sample))
    report["image_bytes"] = 0
    label_types = defaultdict(Counter)
    domain = DOMAINS.get(dataset_id) or source.get("domain") or "unclassified"
    domain = {"solar": "photovoltaic", "pcb": "printed circuit boards"}.get(domain, domain)
    tier = source.get("tier") or ("synthetic" if domain.startswith("synthetic") else "inspection")
    for path in photos:
        row = dict(
            dataset_id=dataset_id, relative_path=path.relative_to(root).as_posix(),
            licence_class=source["licence_class"], bytes=path.stat().st_size,
            domain=domain, tier=tier, sampling_cap_required=int(dataset_id == "caxton-3d-print"),
            has_box=0, has_mask=0,
            split=next((SPLITS[p.lower()] for p in path.relative_to(dataset_root).parts[:-1]
                        if p.lower() in SPLITS), ""),
        )
        report["image_bytes"] += row["bytes"]
        if dataset_id == "ceramic-mendeley":
            row["source_variant"] = "processed" if "amostra_processada" in path.parts else "original"
            report[f"{row['source_variant']}_images"] += 1
        if dataset_id == "raw-fabrid":
            row["source_variant"] = "patch" if any(part.lower() == "mvtec" for part in path.parts) else "full_resolution"
            report[f"{row['source_variant']}_images"] += 1
        row["sha256"] = digest(path)
        first_pass_path = baseline.get(row["sha256"], "")
        if first_pass_path and first_pass_path.split("/")[1] != dataset_id:
            row["first_pass_exact_path"] = first_pass_path
            report["first_pass_exact"] += 1
        graphic = None
        thumbnail = None
        try:
            with Image.open(path) as image:
                row.update(width=image.width, height=image.height, mode=image.mode)
                if path in sample:
                    image.load()
                    report["sample_decoded"] += 1
                image.draft("L", (128, 128))
                oriented = ImageOps.exif_transpose(image)
                thumbnail = oriented.convert("L").resize((16, 16), Image.Resampling.LANCZOS).tobytes()
                graphic = fingerprint(oriented)
                row["perceptual_hash"] = f"{graphic:016x}"
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            row["decode_error"] = str(error)
            report["decode_errors"] += 1
        row["catalogue_label_type"] = source["catalogue_labels"]
        if "width" in row:
            try:
                if dataset_id == "wood-sawn":
                    kind, objects, image_class, unsupported = wood_annotation(
                        path, root, dataset_root, row["width"], row["height"],
                    )
                else:
                    kind, objects, image_class, unsupported = annotation(
                        path, dataset_root, row["width"], row["height"], coco,
                    )
                report["unconverted_records"] += unsupported
                if kind:
                    row["label_type"] = kind
                    row["has_box"] = int(any(
                        (box := item.get("box_xywh")) and box[2] > 0 and box[3] > 0
                        for item in objects
                    ))
                    row["has_mask"] = int(any(
                        item.get("mask_path") or any(item.get("polygons_xy", []))
                        for item in objects
                    ))
                    labels.write(json.dumps({"image": row["relative_path"], "kind": kind,
                                             "objects": objects, "image_class": image_class},
                                            ensure_ascii=False) + "\n")
                    report["images_with_labels"] += 1
            except (ImportError, IndexError, KeyError, ValueError, OSError, TypeError,
                    ElementTree.ParseError):
                report["label_errors"] += 1
        canonical, kind, match_path, distance = duplicates.match(row, graphic, thumbnail)
        row.update(canonical_path=canonical, duplicate_kind=kind, duplicate_match_path=match_path,
                   hamming_distance=distance)
        if kind:
            report[kind] += 1
            if match_path.split("/")[1] != dataset_id:
                report[f"cross_dataset_{kind}"] += 1
        metrics = label_types[row.get("label_type", "unlabelled")]
        metrics.update(images=1, image_bytes=row["bytes"], images_with_boxes=row["has_box"],
                       images_with_masks=row["has_mask"],
                       images_with_weak_masks=int(row["has_mask"] and row.get("label_type") == "weak_mask"),
                       images_with_boxes_or_masks=int(row["has_box"] or row["has_mask"]))
        writer.writerow(row)
    report["images_without_converted_labels"] = len(photos) - report["images_with_labels"]
    return dict(report, licence_class=source["licence_class"], catalogue_count=source["catalogue_count"],
                domain=domain, tier=tier, by_label_type=dict(label_types),
                archive_bytes=sum(a["bytes"] for a in source["archives"].values()),
                archive_count=len(source["archives"]), download_complete=source["complete"],
                licence_present=(root / "raw" / dataset_id / source["licence_file"]).is_file())


def summarize(reports):
    by_class = defaultdict(Counter)
    by_domain = defaultdict(Counter)
    by_label_type = defaultdict(Counter)
    total = Counter()
    for report in reports.values():
        aggregates = (total, by_class[report["licence_class"]], by_domain[report["domain"]])
        for stats in aggregates:
            stats.update(archive_bytes=report["archive_bytes"])
        for label_type, counts in report["by_label_type"].items():
            by_label_type[label_type].update(counts)
            for stats in aggregates:
                stats.update(counts)
    return dict(total=total, by_class=dict(by_class), by_domain=dict(by_domain),
                by_label_type=dict(by_label_type))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--catalogue", required=True, type=Path)
    parser.add_argument("--baseline", type=Path, help="First-pass index for cross-dataset SHA-256 matches")
    parser.add_argument("--holdout-reference", type=Path, help="Existing reference images outside the corpus image tree")
    options = parser.parse_args()
    allowed = datasets(options.catalogue)
    raw = options.root / "raw"
    output = options.root / "index"
    output.mkdir(parents=True, exist_ok=True)
    with (output / ".index.lock").open("a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        sources = [json.loads(path.read_text(encoding="utf-8")) for path in raw.glob("*/SOURCE.json")]
        if any(s["dataset_id"] not in allowed
               or s["licence_class"] != allowed[s["dataset_id"]]["class"] for s in sources):
            parser.error("Excluded dataset or licence mismatch found in raw")
        if any(path.name not in allowed for path in (options.root / "images").glob("*")):
            parser.error("Excluded or unrecognized dataset found in images")
        sources.sort(key=lambda source: (source["licence_class"], source["dataset_id"]))
        if options.holdout_reference:
            reference = options.holdout_reference.resolve()
            images = (options.root / "images").resolve()
            if reference.is_relative_to(images) or images.is_relative_to(reference):
                parser.error("Reference must be outside the corpus image tree")
            matches = list(holdout_matches(options.root, sources, reference))
            if matches:
                parser.error("Hold-out sample match requires review: " + ", ".join(matches))
        baseline = {}
        if options.baseline:
            with options.baseline.open(newline="", encoding="utf-8") as stream:
                for row in csv.DictReader(stream):
                    baseline.setdefault(row["sha256"], row["relative_path"])
        duplicates = Duplicates(cross_dataset=len(sources) > 1)
        verified = {}
        temporary = output / "corpus.csv.tmp"
        with temporary.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(stream, FIELDS)
            writer.writeheader()
            for source in sources:
                dataset_id = source["dataset_id"]
                if not (options.root / "images" / dataset_id).exists():
                    continue
                destination = options.root / "labels" / dataset_id
                destination.mkdir(parents=True, exist_ok=True)
                temporary_labels = destination / "labels.ndjson.tmp"
                with temporary_labels.open("w", encoding="utf-8") as labels:
                    verified[dataset_id] = index_dataset(options.root, source, writer, duplicates, labels, baseline)
                temporary_labels.replace(destination / "labels.ndjson")
                print(dataset_id, verified[dataset_id], flush=True)
        temporary.replace(output / "corpus.csv")
        write_json(output / "verification.json", verified)
        write_json(output / "summary.json", summarize(verified))


if __name__ == "__main__":
    main()
