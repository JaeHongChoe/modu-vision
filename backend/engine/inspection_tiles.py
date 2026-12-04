"""Photo-coordinate windows shared by the engine, runtime and exported package."""

import math


def windows(size, tile, overlap, limit=64):
    if tile <= 0 or not 0 <= overlap < tile:
        raise ValueError("타일 크기와 겹침 폭을 확인하십시오.")
    step = tile - overlap
    w, h = size
    nx, ny = (1 + math.ceil(max(0, n - tile) / step) for n in size)
    if nx * ny > limit:
        raise ValueError(f"사진당 최대 {limit}개 타일을 지원합니다. 더 큰 타일을 선택하십시오.")
    for iy in range(ny):
        y = min(iy * step, max(0, h - tile))
        for ix in range(nx):
            x = min(ix * step, max(0, w - tile))
            yield x, y, min(x + tile, w), min(y + tile, h)


def clipped(labels, window):
    x, y, r, b = window
    visible = []
    partial = False
    for l, t, right, bottom, cls in labels:
        a, c = max(x, l), min(r, right)
        d, e = max(y, t), min(b, bottom)
        if a < c and d < e:
            if (c-a)*(e-d) >= .25*(right-l)*(bottom-t):
                visible.append([a-x, d-y, c-x, e-y, cls])
            else:
                partial = True
    return visible, partial


def texture(im, box):
    """Rank reviewed background candidates by gradient energy at a fixed scale."""
    import numpy as np
    arr = np.asarray(im.crop(box).convert("L").resize((64, 64)), dtype=np.float32)
    return np.square(np.diff(arr, axis=1)).mean() + np.square(np.diff(arr, axis=0)).mean()


def detection_rows(recipe, work):
    from PIL import Image
    for index, (path, labels, split, *_) in enumerate(recipe["rows"]):
        with Image.open(path) as im:
            positives = []
            empty = []
            for box in windows(im.size, recipe["tileSize"], recipe["tileOverlap"]):
                truth, partial = clipped(labels, box)
                if truth:
                    positives.append((box, truth))
                elif not partial:
                    empty.append(box)
            if split == "train":
                empty.sort(key=lambda box: texture(im, box), reverse=True)
                empty = empty[:max(1, len(positives)//3)]
            for j, (box, truth) in enumerate(positives + [(box, []) for box in empty]):
                dest = work / f"det-{index}-{j}.png"
                im.crop(box).convert("RGB").save(dest, compress_level=1)
                yield str(dest), truth, split


def mask_regions(mask):
    """Index connected regions once per source photo, including touching classes."""
    import numpy as np
    from scipy.ndimage import label

    ids = np.zeros(mask.shape, np.int32)
    offset = 0
    for cls in np.unique(mask):
        if cls in (0, 255):
            continue
        regions, count = label(mask == cls, structure=np.ones((3, 3)))
        active = regions > 0
        ids[active] = regions[active] + offset
        offset += count
    return ids, np.bincount(ids.ravel())


def clipped_mask(crop, window, ids, areas):
    import numpy as np

    x, y, r, b = window
    tile_ids = ids[y:b, x:r]
    visible = np.bincount(tile_ids.ravel(), minlength=len(areas))
    too_small = visible < .25 * areas
    too_small[0] = False
    result = np.array(crop)
    result[too_small[tile_ids]] = 255
    return result


def check_splits(rows, digests):
    """The snapshot builder supplies content hashes, the benchmark symlinks sources."""
    from pathlib import Path
    seen = {}
    for path, _, split, *_ in rows:
        identity = digests.get(path) or str(Path(path).resolve())
        if seen.setdefault(identity, split) != split:
            raise ValueError("같은 원본 사진이 둘 이상의 타일 분할에 포함되어 있습니다.")
