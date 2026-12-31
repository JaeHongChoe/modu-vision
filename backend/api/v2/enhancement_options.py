"""Schema for enhancement recipes and aligned training pairs."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class EnhancementParameters(Strict):
    name: str = Field(min_length=1, max_length=80)
    method: Literal["denoise", "deblur", "clahe", "flat_field", "illumination", "sharpen",
                    "bicubic", "lanczos", "realesrnet", "restoration"]
    scale: Literal[1, 2, 3, 4] | None = None
    strength: float | None = Field(None, gt=0, le=16)
    sigma: float | None = Field(None, ge=.3, le=5)
    regularization: float | None = Field(None, ge=.001, le=1)
    clipLimit: float | None = Field(None, ge=.5, le=4)
    gamma: float | None = Field(None, ge=.3, le=3)
    referenceGrid: list[float] | None = Field(None, min_length=9, max_length=9)
    modelId: str | None = Field(None, pattern=r"^job_enhance_[a-f0-9]{32}$")


class ResolvedEnhancementRecipe(EnhancementParameters):
    scale: Literal[1, 2, 3, 4]
    version: Literal[1]
    graphSha256: str | None = None
    weightSha256: str | None = None
    weightSource: str | None = None
    weightLicence: str | None = None


# Parameters that apply to the selected operation. None means the caller must supply a value.
def recipe_defaults(method):
    return {
        "denoise": dict(strength=4.), "deblur": dict(sigma=1., regularization=.02),
        "clahe": dict(clipLimit=2.), "flat_field": dict(referenceGrid=None),
        "illumination": dict(gamma=.7), "sharpen": dict(sigma=1., strength=.5),
        "bicubic": dict(scale=2), "lanczos": dict(scale=2),
        "realesrnet": {}, "restoration": dict(modelId=None),
    }[method]


def default_scale(method):
    return recipe_defaults(method).get("scale", 4 if method == "realesrnet" else 1)


class EnhancementRecipe(EnhancementParameters):
    @model_validator(mode="after")
    def parameters(self):
        defaults = recipe_defaults(self.method)
        for field in type(self).model_fields.keys() - {"method", "name"}:
            value = getattr(self, field)
            if field not in defaults and value is not None:
                raise ValueError(f"{field} 설정은 이 방식에서 사용할 수 없습니다.")
            if field in defaults and value is None:
                setattr(self, field, defaults[field])
                if defaults[field] is None:
                    raise ValueError(f"{field} 설정이 필요합니다.")
        if self.method == "sharpen" and self.strength > 2:
            raise ValueError("선명화 강도는 2 이하로 입력하십시오.")
        if self.referenceGrid and not all(1 <= v <= 255 for v in self.referenceGrid):
            raise ValueError("평탄장 기준 밝기는 1~255입니다.")
        if self.method in ("bicubic", "lanczos") and self.scale == 1:
            raise ValueError("확대 배율은 2~4입니다.")
        return self

    def resolved(self):
        blob = self.model_dump(exclude_none=True)
        blob.setdefault("scale", default_scale(self.method))
        return dict(blob, version=1)


class RestorationDegradation(Strict):
    blurSigma: float = Field(1.2, ge=0, le=5)
    noiseSigma: float = Field(5, ge=0, le=30)
    light: float = Field(.65, ge=.2, le=1)
    downscale: int = Field(2, ge=1, le=4)


class RestorationPair(Strict):
    highPhotoId: str
    lowPhotoId: str | None = None
    scene: str = Field(min_length=1, max_length=128)


class RestorationTraining(Strict):
    pairs: list[RestorationPair] = Field(min_length=6, max_length=500)
    degradation: RestorationDegradation | None = None
    epochs: int = Field(8, ge=1, le=50)
    seed: int = Field(42, ge=0, le=2147483647)
    learningRate: float = Field(.001, ge=.00001, le=.01)

    @model_validator(mode="after")
    def mode(self):
        if any(bool(row.lowPhotoId) == bool(self.degradation) for row in self.pairs):
            raise ValueError("실제 입력 사진 또는 합성 열화 설정 중 하나를 선택하십시오.")
        return self
