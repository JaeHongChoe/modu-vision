from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

Kind = Literal[
    "scratch", "crack", "spot", "stain", "chip", "dent", "discolouration", "particle"
]


class Synthesis(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    mode: Literal["syntheticOnly", "mixed"] = "syntheticOnly"
    kinds: list[Kind] = Field(
        default_factory=lambda: [
            "scratch",
            "crack",
            "spot",
            "stain",
            "chip",
            "dent",
            "discolouration",
            "particle",
        ],
        min_length=1,
        max_length=8,
    )
    size: list[Annotated[int, Field(ge=3, le=1024)]] = Field(default_factory=lambda: [8, 48], min_length=2, max_length=2)
    contrast: list[Annotated[float, Field(ge=0.01, le=1)]] = Field(
        default_factory=lambda: [0.15, 0.8], min_length=2, max_length=2
    )
    blur: list[Annotated[float, Field(ge=0, le=16)]] = Field(
        default_factory=lambda: [0, 2], min_length=2, max_length=2
    )
    orientation: list[Annotated[float, Field(ge=-360, le=360)]] = Field(
        default_factory=lambda: [0, 180], min_length=2, max_length=2
    )
    roiFraction: list[Annotated[float, Field(ge=0, le=1)]] = Field(
        default_factory=lambda: [0, 0, 1, 1], min_length=4, max_length=4
    )
    syntheticPerGood: float = Field(default=1, gt=0, le=4)
    realFraction: float = Field(default=1, ge=0, le=1)
    pasteFraction: float = Field(default=0, ge=0, le=1)
    targetClass: str | None = Field(default=None, max_length=160)

    @model_validator(mode="after")
    def ranges(self):
        for pair, low, high in (
            (self.size, 3, 1024),
            (self.contrast, 0.01, 1),
            (self.blur, 0, 16),
            (self.orientation, -360, 360),
        ):
            if not low <= pair[0] <= pair[1] <= high:
                raise ValueError("생성 범위의 최소값과 최대값을 확인하십시오.")
        l, t, r, b = self.roiFraction
        if not (0 <= l < r <= 1 and 0 <= t < b <= 1):
            raise ValueError("사진에 대한 관심 영역 비율을 확인하십시오.")
        if self.mode == "syntheticOnly" and self.pasteFraction:
            raise ValueError("실제 결함 붙여넣기는 혼합 학습에서만 사용할 수 있습니다.")
        return self
