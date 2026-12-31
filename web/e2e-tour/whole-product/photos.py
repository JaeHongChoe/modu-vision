"""Photos of the tour: public circuit boards (VisA, CC BY 4.0) for sorting and for good photos only, drawn metal
plates for boxes, turned boxes, areas and printed codes. ``VISA`` is the unpacked data set; nothing is downloaded.
"""
import csv
import json
import math
import os
import random
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(os.environ["WALK"]) / "photos"
VISA = Path(os.environ["VISA"])
RNG = random.Random(20261229)
W, H = 640, 480
COPIES = []


def boards(part):
    good, bad = [], []
    for name, label, _ in csv.reader((VISA / part / "image_anno.csv").open(encoding="utf-8")):
        if label != "label":
            (good if label == "normal" else bad).append((VISA / name, label))
    RNG.shuffle(good)
    RNG.shuffle(bad)
    return good, bad


def save(source, target):
    COPIES.append((source, target))


def shrink(pair, width=900):
    source, target = pair
    target.parent.mkdir(parents=True, exist_ok=True)
    with Image.open(source) as image:
        image = image.convert("RGB")
        image.thumbnail((width, width))
        image.save(target, quality=90)


def plate(seed):
    rng = random.Random(seed)
    tone = rng.randint(150, 176)
    image = Image.effect_noise((W, H // 8), 22).resize((W * 3, H)).crop((W, 0, 2 * W, H)).convert("L")
    image = Image.blend(Image.new("L", (W, H), tone), image, .22).convert("RGB")
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 0, W, 26), fill="#23272d")
    draw.rectangle((0, H - 26, W, H), fill="#23272d")
    shift = rng.randint(-8, 8)
    for x in (70, W - 70):
        for y in (80, H - 80):
            draw.ellipse((x - 25 + shift, y - 25, x + 25 + shift, y + 25), fill="#5b6067")
            draw.ellipse((x - 19 + shift, y - 19, x + 19 + shift, y + 19), fill="#15181c")
    return image, rng


def scratch(image, rng):
    draw = ImageDraw.Draw(image)
    x, y, a, n = rng.randint(140, 400), rng.randint(110, 330), rng.uniform(-.7, .7), rng.randint(90, 150)
    line = [(x + i * math.cos(a), y + i * math.sin(a) + 4 * math.sin(i / 17)) for i in range(0, n, 5)]
    draw.line([(p, q + 2) for p, q in line], fill="#e8eaec", width=2)
    draw.line(line, fill="#33302e", width=4)
    return [(p, q - 5) for p, q in line] + [(p, q + 6) for p, q in reversed(line)]


def dent(image, rng):
    x, y, r = rng.randint(150, 480), rng.randint(120, 350), rng.randint(16, 28)
    ring = [(x + r * math.cos(t / 12 * math.tau) * 1.15, y + r * math.sin(t / 12 * math.tau)) for t in range(12)]
    layer = Image.new("L", image.size)
    ImageDraw.Draw(layer).polygon(ring, fill=235)
    image.paste(Image.new("RGB", image.size, "#3d3a3c"), mask=layer.filter(ImageFilter.GaussianBlur(3)))
    ImageDraw.Draw(image).arc((x - r, y - r, x + r, y + r), 20, 120, fill="#dfe2e6", width=3)
    return ring


def plates(folder, count, clean, seed):
    folder.mkdir(parents=True)
    rows = {}
    for i in range(count):
        image, rng = plate(seed + i)
        marks = []
        for k in range(0 if i < clean else 1 + (i % 5 == 0)):
            name, draw = (("긁힘", scratch), ("찍힘", dent))[(i + k) % 2]
            marks.append((name, draw(image, rng)))
        name = f"plate-{i + 1:03}.png"
        image.filter(ImageFilter.GaussianBlur(.5)).save(folder / name)
        rows[name] = marks
    return rows


def main():
    good, bad = boards("pcb1")
    melt = [p for p in bad if "melt" in p[1]]
    harm = [p for p in bad if p not in melt and ("bent" in p[1] or "scratch" in p[1])]
    rest = [p for p in bad if p not in melt and p not in harm]
    train = [("양품", p) for p, _ in good[:240]] + [("납땜 뭉침", p) for p, _ in melt[:38]] + \
            [("외형 손상", p) for p, _ in harm[:18]]
    RNG.shuffle(train)
    for i, (label, path) in enumerate(train):
        save(path, ROOT / "sort" / label / f"board-{i + 1:03}.jpg")
    # 네 장은 이름표를 틀리게 넣는다. 사람이 나중에 바로잡는다.
    for i, (path, _) in enumerate(good[240:244]):
        save(path, ROOT / "sort" / "외형 손상" / f"board-{297 + i:03}.jpg")
    truth, defects, at = {}, melt[38:] + harm[18:] + rest, 244
    RNG.shuffle(defects)
    for day in range(8):
        share = defects[day::8]
        items = [(p, "NG") for p, _ in share] + [(p, "OK") for p, _ in good[at:at + 36 - len(share)]]
        at += 36 - len(share)
        RNG.shuffle(items)
        for i, (path, verdict) in enumerate(items):
            name = f"D{day}-{i + 1:03}.jpg"
            save(path, ROOT / "days" / str(day) / name)
            truth[name] = verdict
    for i, (path, _) in enumerate(good[at:at + 40]):
        save(path, ROOT / "more" / f"more-{i + 1:03}.jpg")
    at += 40
    for i, (path, _) in enumerate(good[at:at + 6] + defects[:3]):
        save(path, ROOT / "feed" / f"line-{i + 1:03}.jpg")
    (ROOT / "feed").mkdir(parents=True)
    (ROOT / "feed" / "line-010.jpg").write_bytes(b"not a photo")
    # 검사자가 스무 장을 확인하는 걸음에서 쓴다.
    at += 6
    for i, (path, _) in enumerate(good[at:at + 40]):
        save(path, ROOT / "twenty" / ("keys" if i < 20 else "mouse") / f"part-{i + 1:03}.jpg")
    calm, odd = boards("pcb4")
    for i, (path, _) in enumerate(calm[:80]):
        save(path, ROOT / "good" / f"unit-{i + 1:03}.jpg")
    for i, (path, _) in enumerate(calm[80:92] + odd[:12]):
        save(path, ROOT / "good-check" / f"unit-{101 + i}.jpg")

    boxes = {}
    for name, marks in plates(ROOT / "boxes", 120, 40, 1000).items():
        boxes[name] = [dict(cls=cls, x=min(x for x, _ in ring), y=min(y for _, y in ring),
                            w=max(x for x, _ in ring) - min(x for x, _ in ring),
                            h=max(y for _, y in ring) - min(y for _, y in ring)) for cls, ring in marks]
    plates(ROOT / "boxes-check", 24, 14, 5000)
    for name, marks in plates(ROOT / "areas", 60, 20, 3000).items():
        (ROOT / "areas" / name).with_suffix(".json").write_text(json.dumps(dict(
            version="5.0.0", flags={}, imagePath=name, imageHeight=H, imageWidth=W,
            shapes=[dict(label=cls, points=ring, shape_type="polygon", flags={}) for cls, ring in marks]),
            ensure_ascii=False), encoding="utf-8")
    turned = {}
    (ROOT / "turned").mkdir()
    for i in range(24):
        image, _ = plate(8000 + i)
        angle, cx, cy = (i * 37) % 160 - 80, 300 + i % 7 * 6, 230 + i % 5 * 6
        clip = Image.new("RGBA", (190, 58), "#2f4156")
        ImageDraw.Draw(clip).rectangle((8, 8, 34, 50), fill="#d8b04a")
        clip = clip.rotate(-angle, expand=True, resample=Image.Resampling.BICUBIC)
        image.paste(clip, (cx - clip.width // 2, cy - clip.height // 2), clip)
        name = f"clip-{i + 1:03}.png"
        image.save(ROOT / "turned" / name)
        turned[name] = dict(cx=cx, cy=cy, width=190, height=58, angle=angle)
    (ROOT / "codes").mkdir()
    font = ImageFont.truetype(os.environ["CODE_FONT"], 46) if os.environ.get("CODE_FONT") else ImageFont.load_default(46)
    for i in range(12):
        image = Image.new("RGB", (460, 150), "#e9e7df")
        ImageDraw.Draw(image).text((40 + i % 3 * 5, 48 + i % 2 * 4), f"LK-{RNG.randint(100000, 999999)}", "#22252a", font)
        image.filter(ImageFilter.GaussianBlur(.7)).save(ROOT / "codes" / f"code-{i + 1:02}.png")
    (ROOT / "facts.json").write_text(json.dumps(dict(truth=truth, boxes=boxes, turned=turned), ensure_ascii=False),
                                     encoding="utf-8")
    with ProcessPoolExecutor(4) as pool:
        list(pool.map(shrink, COPIES, chunksize=16))


if __name__ == "__main__":
    main()
