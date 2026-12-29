"""Display sufficient conditions without widening the accepted range."""
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP


def rule_limit(value, relation, *, percent=False):
    scale = 100 if percent else 1
    raw = Decimal(str(value)).quantize(Decimal("0.000000001"), rounding=ROUND_HALF_UP) * scale
    direction = ROUND_CEILING if relation in ("이상", "초과") else ROUND_FLOOR
    rounded = raw.quantize(Decimal("0.0001"), rounding=direction)
    text = format(rounded, "f").rstrip("0").rstrip(".")
    if percent:
        return text + "%"
    return text + ".0" if "." not in text and isinstance(value, float) and value.is_integer() else text
