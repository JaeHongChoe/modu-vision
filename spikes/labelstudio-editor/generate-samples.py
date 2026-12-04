"""Regenerate the two synthetic inspection fixtures with Pillow."""

from pathlib import Path
from random import Random

from PIL import Image, ImageDraw

destination = Path(__file__).parent / "public"
destination.mkdir(exist_ok=True)
rng = Random(42)

image = Image.new("RGB", (4000, 3000), "#242b32")
draw = ImageDraw.Draw(image)
draw.rounded_rectangle((240, 260, 3759, 2739), radius=240, fill="#b1b9c1", outline="#dce3e9", width=15)
draw.rounded_rectangle((390, 410, 3609, 2589), radius=150, fill="#8b9baa", outline="#566672", width=12)
for y in range(555, 2460, 5):
    shade = rng.randrange(112, 160)
    draw.line((500, y, 3490, y), fill=(shade - 6, shade, shade + 9))
for x, y in [(550, 550), (3450, 550), (550, 2450), (3450, 2450)]:
    draw.ellipse((x - 86, y - 86, x + 86, y + 86), fill="#25303b", outline="#b9c6d1", width=14)
draw.line([(690, 1060), (765, 1000), (841, 1050), (918, 941), (1100, 1000)], fill="#323944", width=20)
draw.polygon([(1930, 758), (2350, 895), (2125, 1160), (2050, 1000)], fill="#465e69")
draw.line([(2230, 2020), (2370, 2060), (2490, 2010)], fill="#37434b", width=32)
image.save(destination / "sample-4000.jpg", quality=88, optimize=True)
image.resize((1200, 900), Image.Resampling.LANCZOS).save(destination / "sample-1200.jpg", quality=88, optimize=True)
