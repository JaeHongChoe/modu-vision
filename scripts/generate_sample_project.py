"""Generate the bundled classification practice photographs from procedural shapes."""
from pathlib import Path
import random

from PIL import Image, ImageDraw


def main():
    root = Path(__file__).resolve().parents[1] / "backend/api/v2/sample_photos"
    for label in ("OK", "NG"):
        folder = root / label
        folder.mkdir(parents=True, exist_ok=True)
        for index in range(12):
            rng = random.Random(index)
            image = Image.new("RGB", (160, 128), (224, 226, 230))
            draw = ImageDraw.Draw(image)
            x, y = 80 + rng.randint(-7, 7), 64 + rng.randint(-7, 7)
            radius = rng.randint(42, 49)
            draw.ellipse((x-radius+3, y-radius+4, x+radius+3, y+radius+4), fill=(180, 182, 188))
            for ring in range(radius, 0, -1):
                shade = 151 + (radius - ring) // 2 + rng.randint(-4, 4)
                draw.ellipse((x-ring, y-ring, x+ring, y+ring), fill=(shade, shade+2, shade+6))
            draw.ellipse((x-11, y-11, x+11, y+11), fill=(59, 62, 70))
            if label == "NG":
                dx, dy = rng.randint(-6, 6), rng.randint(-5, 5)
                draw.line((x-29+dx, y+13+dy, x+20+dx, y+29+dy), fill=(135, 37, 29), width=11)
                draw.line((x-28+dx, y+13+dy, x+19+dx, y+29+dy), fill=(45, 24, 21), width=5)
            image.save(folder / f"part-{index+1:02d}.png", optimize=True)


if __name__ == "__main__":
    main()
