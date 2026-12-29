"""연습용 금속 원판. 첫날 찍힘과 긁힘, 다음 날 가장자리 깨짐."""
import json
import os
import random
import shutil
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter
from backend.engine.shared_accounts import AccountStore

root = Path(os.environ["WALK"])
accounts = AccountStore(root / "team/accounts/accounts.sqlite")
accounts.create_user(os.environ["ENGINEER"], os.environ["TEMPORARY"], actor=accounts.users()[0]["id"])
rng = random.Random(812)
for batch, count in (("first", 40), ("inspect", 20), ("more", 30)):
    for i in range(count):
        x, y = rng.randint(88, 104), rng.randint(88, 104)
        bad = i % 2 == 1
        folder = root / batch
        if batch != "inspect":
            misplaced = batch == "more" and i in (0, 2)
            folder /= "불량" if bad or misplaced else "양품"
        folder.mkdir(exist_ok=True, parents=True)
        light = rng.randint(160, 225)
        photo = Image.new("RGB", (192, 192), "#292e35")
        draw = ImageDraw.Draw(photo)
        for r in range(76, 13, -1):
            v = light + rng.randrange(-6, 6) - (25 if r > 70 else 0)
            draw.ellipse((x-r, y-r, x+r, y+r), fill=(v, v+3, v+6))
        a, b = x+rng.randint(-23, 23), y+rng.randint(25, 47)
        if bad:
            if batch == "more" and i % 3 == 0:
                draw.polygon([(x-18, y-81), (x+22, y-80), (x+3, y-44)], fill="#292e35")
            elif i % 4 == 1:
                draw.ellipse((a-10, b-10, a+10, b+10), fill="#392018")
            else:
                draw.line((a-30, b-19, a+26, b+7), fill="#111111", width=4)
        photo.save(folder / f"{batch}{i:02}.png")
good = root / "first/양품"
shutil.copy(good / "first00.png", good / "copy.png")
(good / "broken.png").write_bytes(b"invalid")

# 양품으로 분류되기 쉬운 원판에 작은 찍힘과 판독이 어려운 흐림을 넣습니다.

for name in ("mouse",):
    (root / name).mkdir()
    for i in range(50):
        image = Image.open(root / "inspect" / f"inspect{2*(i%10):02}.png")
        pen = ImageDraw.Draw(image)
        if i % 2:
            pen.ellipse((97, 129, 101, 133), fill="#392018")
        if i >= 48:
            image = image.filter(ImageFilter.GaussianBlur(4))
        image.putpixel((1, 1), (i, len(name), 31))
        image.save(root / name / f"{name}{i:02}.png")
# 예비 검사에서 작은 점 하나의 밝기로도 판정이 달라졌습니다.
# 재검으로 갔던 원판을 골랐으므로 이 자료로 모델 성능을 추정하지 않습니다.
for batch, offset in (("click", 0), ("point", 2), ("board", 3)):
    (root / batch).mkdir()
    for i in range(50):
        j = i if i >= 48 else 40 + i % 8
        if batch != "click" and j == 40:
            j = 42
        image = Image.open(root / "mouse" / f"mouse{j:02}.png")
        image.putpixel((5 + i, 5 + offset), (42, 46, 53))
        image.save(root / batch / f"{batch}{i:02}.png")

(root / "inputs" / "feed").mkdir(parents=True)
(root / "arrivals").mkdir()
for i in range(4):
    image = Image.open(root / "inspect" / f"inspect{i:02}.png")
    ImageDraw.Draw(image).rectangle((1, 1, 3, 3), fill="black")
    image.save(root / "arrivals" / f"{i}.png")
(root / "folders.json").write_text(json.dumps({"input": {"원판 입고": str(root / "inputs" / "feed")}, "output": {}}))
