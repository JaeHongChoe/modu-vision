"""각 검사에서 원판 번호로 정한 판정을 화면과 세 형식의 파일에 대조합니다."""
import csv
import json
import os
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from pathlib import Path


def sheets(path):
    with zipfile.ZipFile(path) as book:
        for name in book.namelist():
            if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name):
                sheet = ET.fromstring(book.read(name))
                yield [["".join(cell.itertext()) for cell in row]
                       for row in sheet.iterfind(".//{*}row")]


def report_rows(path):
    html = path.read_text(encoding="utf-8")
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
        if re.search(r"\.png", row):
            yield [re.sub("<[^>]+>", "", cell)
                   for cell in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)]


def check(label, expected, pairs):
    actual = Counter(pairs)
    print(label, sum(actual.values()), Counter(v for _, v in actual.elements()),
          "기대와 다름", sum((expected - actual).values()),
          "파일명 차이", Counter(f for f, _ in actual.elements()) != Counter(f for f, _ in expected.elements()))
    return actual


def truth(batch, done):
    def verdict(i):
        if batch == "inspect":
            if i % 2:
                return "불합격"
        elif i >= 48:
            return "재검"
        elif i % 2:
            return "불합격"
        return "합격" if done else "재검"

    return Counter((f"{batch}{i:02}.png", verdict(i))
                   for i in range(20 if batch == "inspect" else 50))


def compare(stage, expected):
    book = list(sheets(stage + ".xlsx"))
    table = list(report_rows(Path(stage + ".html")))
    with open(stage + ".csv", encoding="utf-8-sig", newline="") as f:
        data = list(csv.reader(f))
    print(stage, book[2])
    files = []
    for label, rows, col in [
        ("CSV", data[1:], data[0].index("현재 판정")),
        ("HTML", table, 4),
        ("XLSX", book[3][1:], book[3][0].index("현재 판정")),
    ]:
        files.append(check(label, expected, ((r[1], r[col]) for r in rows)))
    if files[0] != files[1] or files[0] != files[2]:
        raise ValueError(f"{stage} 파일별 판정 차이")
    print([r for r in book[0] + book[1] if re.search("대기|현재 판정|합격 수|재검률|확정", r[0])])


width = os.environ.get("WIDTH", "1366") + "-"
if width not in ("1366-", "1920-"):
    raise ValueError("WIDTH")


def audit():
    for moment in ("before", "after"):
        compare(width + moment, truth("inspect", moment == "after"))
    with open(width + "record.csv", encoding="utf-8-sig", newline="") as f:
        records = list(csv.DictReader(f))
    with open(width + "record.jsonl", encoding="utf-8") as f:
        lines = [json.loads(line) for line in f]
    check("기록 CSV", truth("inspect", True), ((r["사진"], r["판정"]) for r in records))
    check("기록 JSON", truth("inspect", True), ((r["name"], r["verdict"]) for r in lines))

    # 원본 명세는 재전송한 한 장만 빼며 교체 전후는 각각 셉니다.
    live = Counter([("part.png", "재검"), ("mark.png", "불합격"), ("error.png", "재검"),
                    ("part.png", "불합격"), ("pause.png", "재검")])
    compare(width + "live", live)
    if width == "1366-":
        for batch in ("mouse", "click", "point", "board"):
            compare(width + batch + "-in", truth(batch, False))
        for batch in ("point", "board"):
            compare(width + batch + "-out", truth(batch, True))
    sheet = Path(width + "sheet.html").read_text(encoding="utf-8")
    rows = [row for grid in sheets(width + "sheet.xlsx") for row in grid]
    for label, text in (("HTML", sheet), ("XLSX", str(rows))):
        print(label, "평가표", [item for item in ("확대 보류", "5장", "20.0%", "미측정") if item in text])


audit()
