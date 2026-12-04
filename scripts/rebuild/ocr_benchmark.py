"""Server-only paired held-out synthetic marking trial and unlabelled photo probes."""
import argparse
import io
import random
import statistics
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from backend.engine import ocr_runtime as engine


def sample(i, *, invalid_digit=False):
    rng = random.Random(i)
    code = ("로트" if i % 3 == 0 else "KA") + "-" + str(rng.randrange(100000, 999999))
    if invalid_digit:
        position = 3 + i % 6
        code = code[:position] + "O" + code[position + 1:]
    style = i % 4
    mask = Image.new("L", (320, 72))
    font = ImageFont.truetype("/usr/share/fonts/truetype/nanum/NanumGothicBold.ttf", 40)
    ImageDraw.Draw(mask).text((12, 4), code, font=font, fill=255)
    y, x = np.indices((72, 320))
    background = 168 + 5*np.sin(y/2) + np.random.default_rng(i).normal(0, 4, mask.size[::-1])
    ink = np.asarray(mask)/255
    if style == 2:
        ink *= ((x%4-1)**2 + (y%4-1)**2 <= 2)
    if style == 3:
        background += 36*np.roll(ink, 2, axis=0)
    image = Image.fromarray(np.uint8(np.clip(background - ink * [125, 26, 108, 35][style], 0, 255)))
    image = image.rotate(rng.uniform(-3, 3), resample=Image.Resampling.BICUBIC, fillcolor=168)
    image = image.filter(ImageFilter.GaussianBlur(rng.uniform(.1, 1.15)))
    buf = io.BytesIO()
    image.save(buf, format="PNG")
    return code, buf.getvalue()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("assets", type=Path)
    parser.add_argument("--provider", default="CPUExecutionProvider")
    parser.add_argument("--real", type=Path)
    args = parser.parse_args()
    det, _, _ = engine.load(args.assets, args.provider)
    print("providers", det.get_providers(), flush=True)
    recipe = dict(size=[320,72], automatic=False, regions=[dict(box=[0,0,320,72],rule=dict(length=9))],threshold=None)
    wrong = []
    for i in range(48):
        truth, data = sample(i)
        row = engine.predict(data, recipe, args.assets, args.provider)["readings"][0]
        if row["text"] != truth:
            wrong.append(row["confidence"])
    recipe["threshold"] = max([.90, *wrong])
    exact = review = badpass = passed = 0
    times = []
    for i in range(48, 144):
        truth, data = sample(i)
        start = time.perf_counter()
        res = engine.predict(data, recipe, args.assets, args.provider)
        times.append((time.perf_counter()-start)*1000)
        match = res["readings"][0]["text"] == truth
        exact += match
        review += res["verdict"] == "REVIEW"
        passed += res["verdict"] == "OK"
        badpass += not match and res["verdict"] == "OK"
    print(dict(photos=96, threshold=recipe["threshold"], exact=exact,review=review,wrongPass=badpass,passed=passed,meanMs=statistics.mean(times)),flush=True)
    if args.real:
        # No customer identifiers or readings are printed.
        recipe.update(automatic=True,threshold=None)
        files = sorted(p for p in args.real.rglob("*") if p.suffix.lower() in {".jpg",".png",".jpeg"})[:24]
        times, found = [], 0
        for path in files:
            start = time.perf_counter()
            result = engine.predict(path.read_bytes(), recipe, args.assets, args.provider)
            times.append((time.perf_counter()-start)*1000)
            found += any(row["text"] for row in result["readings"])
        print(dict(real=len(files), detectedNonempty=found,meanMs=statistics.mean(times)))
if __name__ == "__main__":
    main()
