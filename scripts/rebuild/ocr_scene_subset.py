"""Prepare 256 independent, licensed COCO-Text validation word crops on the evaluation server."""

import argparse
import io
import json
import zipfile
from pathlib import Path
from urllib.request import urlopen
from PIL import Image


def prepare(root):
    def read(archive, name):
        with zipfile.ZipFile(root / archive) as source:
            return json.load(source.open(name))

    coco = read("coco.zip", "annotations/captions_train2014.json")
    text = read("text.zip", "cocotext.v2.json")
    licenses = {item["id"]: item for item in coco["licenses"]}
    photos = {item["id"]: item for item in coco["images"]}
    records, seen = [], set()
    for ann in sorted(text["anns"].values(), key=lambda a: a["id"]):
        number = ann["image_id"]
        truth = ann.get("utf8_string", "")
        image = photos[number]
        license = licenses[image["license"]]
        if (
            number in seen
            or text["imgs"][str(number)]["set"] != "val"
            or license["url"].rstrip("/")
            not in (
                "http://creativecommons.org/licenses/by/2.0",
                "https://creativecommons.org/licenses/by/2.0",
            )
            or ann["legibility"] != "legible"
            or ann["class"] != "machine printed"
            or not truth.isascii()
            or len(truth.strip()) < 3
        ):
            continue
        x, y, w, h = ann["bbox"]
        if h < 8 or w < h:
            continue
        name = f"{number}-{ann['id']}.png"
        if not (root / name).is_file():
            url = (
                "https://s3.amazonaws.com/images.cocodataset.org/train2014/"
                + image["file_name"]
            )
            with (
                urlopen(url, timeout=30) as response,
                Image.open(io.BytesIO(response.read())) as source,
            ):
                source.crop(
                    (
                        max(0, int(x) - 2),
                        max(0, int(y) - 2),
                        min(source.width, int(x + w) + 3),
                        min(source.height, int(y + h) + 3),
                    )
                ).save(root / name)
        seen.add(number)
        records.append(
            dict(
                file=name,
                text=truth,
                source=image["flickr_url"],
                license=license,
                annotation=ann["id"],
            )
        )
        if len(records) == 256:
            break
    (root / "manifest.json").write_text(json.dumps(records, indent=2), encoding="utf-8")
    print(len(records))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    prepare(parser.parse_args().root)
