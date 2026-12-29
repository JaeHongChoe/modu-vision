"""What was on the person's screen when they confirmed a photo, as the page measured it.

It is stored with the action, beside ``visibleMs``, and never changed afterwards. It decides nothing: no verdict or refusal reads it.
Reports and daily totals describe the display of photos whose pass still stands. The page is its only source, so it says what a browser reported and proves nothing.
Every key may be missing (a page that could not measure it, an API client). So that the record of one decision stays
small, values with an unknown key, a number outside its bounds or a longer list are dropped as a whole: the decision is
stored without them, a reject as well as a pass, and the log says that it happened (``fitting``).
"""
import logging
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, WrapValidator, model_serializer
from pydantic.json_schema import SkipJsonSchema

# Browser pixels for one pixel of the original photo.
Scale = Annotated[float, Field(gt=0, le=100_000)]
Share = Annotated[float, Field(ge=0, le=1)]
Side = Annotated[int, Field(ge=0, le=100_000)]
# The name of a reason the page showed before the second press. A list of names here would refuse a later reason.
Reason = Annotated[str, StringConstraints(pattern="^[a-z][a-z-]{0,39}$")]


class Seen(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    fittedScale: Scale | None = None      # the whole photo in the window; null: the size of the original is not known
    scale: Scale | None = None            # at the moment of the press
    largestScale: Scale | None = None     # the largest one used since this photo was opened
    neededScale: Scale | None = None      # the project's smallest defect is 12 browser pixels; null: not known
    shareSeenAtNeededScale: Share | None = None   # share of the photo that was on the screen at that scale or larger
    shareSeenAtScale: Share | None = None         # the same at the scale of the press
    # A pass, the needed scale is known and no part of the photo was seen at it (확대 없이 합격). Null: it cannot be said,
    # because the needed scale is not known, or the action is no pass.
    passWithoutEnlargement: bool | None = None
    originalNotSeen: Literal["loading", "not-loaded", "size-unknown", "preview-only"] | None = None
    overlayOn: bool | None = None         # boxes, masks or the explanation map lay over the photo
    adjusted: bool | None = None          # brightness or contrast was changed
    reasons: list[Reason] | None = Field(default=None, max_length=8)   # what the notice before the second press named
    betweenPressesMs: Annotated[int, Field(ge=0, le=86_400_000)] | None = None
    windowWidth: Side | None = None
    windowHeight: Side | None = None
    devicePixelRatio: Annotated[float, Field(gt=0, le=100)] | None = None

    @model_serializer(mode="wrap")
    def as_sent(self, serialise):
        """What is stored is what was sent: a null that was sent stays, a key that was not sent is not added."""
        return {key: value for key, value in serialise(self).items() if key in self.model_fields_set}


def fitting(value, check):
    """What decides nothing must not hold back a decision: values that do not fit count as not sent."""
    try:
        return check(value)
    except ValidationError:
        logging.getLogger(__name__).warning("The values of the screen did not fit; the decision is taken without them")
        return None


# The type of the field in a request. It is left out of the schema the assistant reads: only a page can say what was on
# a screen, and a request of the assistant that names it is refused (``decision_preview.request_decision``).
Hidden = Annotated[SkipJsonSchema[Seen | None], WrapValidator(fitting)]


class PassViews(BaseModel):
    """One call per current human pass. Missing measurements never imply that the photo was too small."""

    withoutEnlargement: int = 0
    unknownScale: int = 0

    def count(self, action):
        seen = action.get("seen") if isinstance(action, dict) else None
        scale = seen.get("neededScale") if isinstance(seen, dict) else None
        if type(scale) not in (int, float) or not 0 < scale <= 100_000:
            self.unknownScale += 1
        elif seen.get("passWithoutEnlargement") is True:
            self.withoutEnlargement += 1

    def lines(self):
        return [f"{label} {count:,}장" for label, count in (
            ("확대 없이 합격", self.withoutEnlargement), ("필요한 배율을 알 수 없음", self.unknownScale)
        ) if count]
