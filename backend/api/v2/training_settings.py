"""Settings submitted by the operator, before the engine resolves defaults."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from .synthesis_options import Synthesis


class Advanced(BaseModel):
    synthesis: Synthesis | None = None
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    unfreezeBlocks: int | None = None
    patchSize: int | None = None
    stride: int | None = None
    model: str | None = None
    splitRatios: list[float] | None = Field(default=None, min_length=3, max_length=3)
    featureBudget: Literal[1, 2] | None = None
    inputMode: Literal["auto", "whole", "tile", "combined"] | None = None
    inputSize: int | None = None
    tileSize: int | None = None
    tileOverlap: int | None = None
    epochs: int | None = None
    patience: int | None = None
    batchSize: int | None = None
    learningRate: float | None = None
    seed: int | None = None
    augmentation: Literal["none", "standard", "strong"] | None = None
    classWeights: dict[str, float] | None = None
    pretrained: bool | None = None
    warmStart: str | None = Field(
        default=None, pattern=r"^job_[A-Za-z0-9][A-Za-z0-9_-]{0,119}$"
    )
