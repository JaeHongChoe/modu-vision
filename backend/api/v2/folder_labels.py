"""Identify names that cannot safely distinguish server folders in a browser."""

from collections import Counter
import unicodedata

from .errors import ApiV2Error


def _invisible(ch):
    return (unicodedata.category(ch) in ("Cf", "Cc", "Zl", "Zp")
            or ch in "\u034f\u115f\u1160\u2800\u3164\uffa0")


def _variant(ch):
    # Match Unicode Variation_Selector, including supplementary-plane selectors.
    return (0xFE00 <= ord(ch) <= 0xFE0F or 0xE0100 <= ord(ch) <= 0xE01EF
            or 0x180B <= ord(ch) <= 0x180D or ord(ch) == 0x180F)


def _key(text):
    # For comparisons only. Never replace a registration key or a Linux path.
    visible = "".join(ch for ch in text if ch.isspace() or not (_invisible(ch) or _variant(ch)))
    return unicodedata.normalize("NFC", " ".join(visible.split()))


def _unsafe(text):
    # An option with an implicit value folds consecutive ASCII spaces.
    return (text != text.strip() or "  " in text or any(map(_invisible, text))
            or not any(unicodedata.category(ch)[0] in "LNPS" for ch in text))


def _destination(row):
    if not row["output"]:
        return None
    # Same label as the inspection screen, including its fallback for unnamed destinations.
    return row["outputName"] or f"{row['name']} · 판정별 복사 폴더"


class FolderLabels:
    """Count all registrations in one registry transaction, including other pages."""

    def __init__(self, db, *, exclude=""):
        self.names = Counter()
        self.destinations = Counter()
        for row in db.execute("select name, output is not null as output, outputName from folders where id!=?",
                              (exclude,)):
            self.names[_key(row["name"])] += 1
            if destination := _destination(row):
                self.destinations[_key(destination)] += 1

    def check(self, row, before=None):
        """When repairing old data, do not block a change to an unrelated label."""
        name = row["name"]
        if before is None or name != before["name"]:
            if _unsafe(name):
                raise ApiV2Error(422, "invalid_folder_name",
                                 "등록 이름에 연속 공백과 보이지 않는 문자를 쓰지 마십시오.")
            if self.names[_key(name)]:
                raise ApiV2Error(409, "folder_name_taken",
                                 "같은 이름의 등록 폴더가 있습니다. 다른 이름을 입력하십시오.")
        destination = _destination(row)
        if destination and (before is None or destination != _destination(before)):
            if _unsafe(destination):
                raise ApiV2Error(422, "invalid_folder_name",
                                 "판정별 복사 폴더 표시 이름에 연속 공백과 보이지 않는 문자를 쓰지 마십시오.")
            if self.destinations[_key(destination)]:
                raise ApiV2Error(409, "folder_output_name_taken",
                                 "같은 이름의 판정별 복사 폴더가 있습니다. 다른 표시 이름을 입력하십시오.")

    def issues(self, row):
        problems = {}
        name = row["name"]
        if _unsafe(name):
            problems["name"] = "등록 이름의 공백이나 보이지 않는 문자를 확인하십시오."
        elif self.names[_key(name)] > 1:
            problems["name"] = "같은 이름으로 보이는 등록이 있습니다. 이름을 변경하십시오."
        destination = _destination(row)
        if destination and (row["outputName"] or "name" not in problems):
            if _unsafe(destination):
                problems["outputName"] = "복사 폴더 표시 이름의 공백이나 보이지 않는 문자를 확인하십시오."
            elif self.destinations[_key(destination)] > 1:
                problems["outputName"] = "판정별 복사 폴더의 표시 이름이 겹칩니다. 표시 이름을 변경하십시오."
        return problems
