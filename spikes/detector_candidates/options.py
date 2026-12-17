"""Training options the GPU comparison reads. Mirrors the product fields that matter.

Photo budget, epoch or step budget, input size, tiling, a frozen-backbone warm-up
followed by a partial unfreeze, and copy-paste. Mosaic stays off.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Options:
    family: str
    size: str
    photo_budget: int
    epochs: int
    step_budget: int | None
    input_size: int
    tile: bool
    tile_size: int
    tile_overlap: int
    frozen_warmup_epochs: int
    unfreeze: str
    copy_paste: bool
    mosaic: bool = False
    batch_size: int = 4
    seed: int = 41
    weights: str | None = None

    def __post_init__(self):
        if self.family not in ("rf-detr", "d-fine", "rt-detrv2"):
            raise ValueError(f"unknown family {self.family}")
        if self.mosaic:
            raise ValueError("mosaic stays off for small defects")
        if self.tile and not 0 <= self.tile_overlap < self.tile_size:
            raise ValueError("tile overlap must be smaller than the tile")
        if self.unfreeze not in ("head", "last_stage", "all"):
            raise ValueError("unfreeze must be head, last_stage or all")
        if self.photo_budget < 1 or self.epochs < 1:
            raise ValueError("budget must be positive")


def from_product(advanced, family, size):
    """Build options from the product's advanced training dict."""
    return Options(
        family=family,
        size=size,
        photo_budget=int(advanced.get("photoBudget", advanced.get("photo_budget", 50))),
        epochs=int(advanced.get("epochs", 20)),
        step_budget=advanced.get("stepBudget"),
        input_size=int(advanced.get("inputSize", 640)),
        tile=bool(advanced.get("tileSize")),
        tile_size=int(advanced.get("tileSize") or 1024),
        tile_overlap=int(advanced.get("tileOverlap") or 256),
        frozen_warmup_epochs=int(advanced.get("frozenWarmupEpochs", 2)),
        unfreeze=advanced.get("unfreeze", "last_stage"),
        copy_paste=bool(advanced.get("copyPaste", True)),
        mosaic=bool(advanced.get("mosaic", False)),
        batch_size=int(advanced.get("batchSize", 4)),
        seed=int(advanced.get("seed", 41)),
        weights=advanced.get("weights"),
    )
