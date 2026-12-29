"""Layout shared by model and field inspection workbooks."""
import math
from unicodedata import east_asian_width
from xml.etree.ElementTree import Element, SubElement


def styles(namespace):
    """Workbook cell formats. Keep numeric values numeric even when wrapped."""
    root = Element("styleSheet", xmlns=namespace)
    fonts = SubElement(root, "fonts", count="3")
    for color, bold in (("15181E", False), ("FFFFFF", True), ("15181E", True)):
        font = SubElement(fonts, "font")
        if bold:
            SubElement(font, "b")
        SubElement(font, "sz", val="10")
        SubElement(font, "color", rgb="FF" + color)
        SubElement(font, "name", val="맑은 고딕")
    fills = SubElement(root, "fills", count="6")
    for pattern in ("none", "gray125"):
        SubElement(SubElement(fills, "fill"), "patternFill", patternType=pattern)
    for color in ("1A52B4", "E8F0FC", "FFFFFF", "F4F5F7"):
        pattern = SubElement(SubElement(fills, "fill"), "patternFill", patternType="solid")
        SubElement(pattern, "fgColor", rgb="FF" + color)
        SubElement(pattern, "bgColor", indexed="64")
    borders = SubElement(root, "borders", count="2")
    SubElement(borders, "border")
    border = SubElement(borders, "border")
    for side in ("left", "right", "top", "bottom"):
        SubElement(SubElement(border, side, style="thin"), "color", rgb="FFE2E4E9")
    base = dict(numFmtId="0", fontId="0", fillId="0", borderId="0")
    SubElement(SubElement(root, "cellStyleXfs", count="1"), "xf", **base)
    formats = SubElement(root, "cellXfs", count="9")
    SubElement(formats, "xf", xfId="0", **base)
    for font, fill, alignment, number in (
        ("1", "2", "left", "0"), ("2", "3", "left", "0"),
        ("0", "4", "left", "0"), ("0", "5", "left", "0"),
        ("0", "4", "center", "0"), ("0", "5", "center", "0"),
        ("0", "4", "center", "1"), ("0", "5", "center", "1"),   # every digit of a long number (``long_number``)
    ):
        style = SubElement(formats, "xf", numFmtId=number, xfId="0", fontId=font, fillId=fill,
                           borderId="1", applyFont="1", applyFill="1", applyBorder="1", applyAlignment="1")
        SubElement(style, "alignment", vertical="center", horizontal=alignment, wrapText="1")
    SubElement(SubElement(root, "cellStyles", count="1"), "cellStyle", name="Normal", xfId="0", builtinId="0")
    return root


def text_width(value):
    return sum(2 if east_asian_width(ch) in ("W", "F") else 1 for ch in str(value))


def long_number(value):
    """A photo number of a restored server has 13 digits. A cell without a number format shows it as 1.77E+12."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 10**11


def widths(table):
    from .report_tables import CRITERION_REASON

    if table.columns == ("항목", "내용"):
        return [39, 64]
    # Size from an initial sample only. Outliers and later rows wrap within the same print width.
    sample = table.rows[:100]
    sizes = []
    for i, title in enumerate(table.columns):
        content = max((text_width(row[i]) for row in sample if row[i] is not None), default=0)
        cap = 36 if title in ("사진", "이전 검사 ID", "영역 식별자", CRITERION_REASON) else 24
        # Such numbers can begin after the sample, and a number does not wrap: a narrow column shows #### for it.
        room = 18 if any(long_number(row[i]) for row in table.rows) else 10
        sizes.append(max(room, text_width(title) + 4, min(cap, content + 5)))
    return sizes


def row_height(row, sizes):
    lines = 1
    for value, width in zip(row, sizes, strict=True):
        if isinstance(value, str):
            usable = max(1, int((width - 2) * .88))
            lines = max(lines, sum(max(1, math.ceil(text_width(part) / usable)) for part in value.split("\n")))
    return min(409, 6 + lines * 16)


def column_letter(number):
    label = ""
    while number:
        number, digit = divmod(number - 1, 26)
        label = chr(65 + digit) + label
    return label


def page_settings(sheet, table, sizes, document, *, trial=False):
    from .display_names import TRIAL_NOTICE

    if table.rows and len(sizes) > 2:
        SubElement(sheet, "autoFilter", ref=f"A1:{column_letter(len(sizes))}{len(table.rows)+1}")
    SubElement(sheet, "pageMargins", left="0.3", right="0.3", top="0.45", bottom="0.5", header="0.2", footer="0.2")
    SubElement(sheet, "pageSetup", paperSize="9", orientation="landscape" if sum(sizes) > 108 else "portrait",
               fitToWidth="1", fitToHeight="0")
    page = SubElement(sheet, "headerFooter")
    notices = [TRIAL_NOTICE] if trial else []
    if not table.rows:
        notices.extend(["&A", "해당 기록이 없습니다."])
    if notices:
        SubElement(page, "oddHeader").text = "&C" + " · ".join(notices)
    footer = SubElement(page, "oddFooter")
    footer.text = f"&L{document}&C&A&R&P / &N"
