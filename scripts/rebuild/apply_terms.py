#!/usr/bin/env python3
"""Apply the term change of docs/rebuild/term-change-2026-12-23.md to a source tree.

    python3 scripts/rebuild/apply_terms.py --check            # every sentence before and after; writes nothing
    python3 scripts/rebuild/apply_terms.py --check --summary  # only the counts and the places left for a hand
    python3 scripts/rebuild/apply_terms.py --apply            # write

Only files tracked by git are read, as UTF-8. The Korean particle after the word follows the new word; a form that is
not in the tables below is left as it is and listed. A second run changes nothing. Exit code: 0, or 3 when a place is
left for a hand (the rest is still written with --apply).
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from collections import Counter, OrderedDict
from pathlib import Path

OLD, NEW = "이름표", "라벨"

# --- Where -----------------------------------------------------------------------------------------------------------
TEXT = {".ts", ".tsx", ".mts", ".cts", ".js", ".mjs", ".cjs", ".css", ".html", ".py", ".sh", ".md", ".toml", ".yml",
        ".yaml", ".txt", ".json"}
# First match wins. None: read by nobody using the product, or a dated record that keeps the words of its day.
AREAS = (
    (r"scripts/(rebuild|tests)/(test_)?apply_terms\.py$", None),
    (r"docs/(manual|deploy\.md$|STATUS\.md$)", "docs"),
    (r"(docs|design|research|src|electron)/", None),
    (r"web/src/api/(generated|fake/sampleReport)\.ts$", None),  # generated files are made again
    (r"web/src/.*\.test\.tsx?$", "web tests"),
    (r"web/src/|web/index\.html$", "web copy"),
    (r"web/(e2e[^/]*|scripts)/|scripts/acceptance/", "browser specs"),
    (r"web/", "README"),
    (r"backend/tests/|scripts/tests/", "backend tests"),
    (r"(backend|deploy|integrations)/", "server sentences"),
    (r"scripts/", "server sentences"),
    (r"[^/]*README[^/]*\.md$", "README"),
)
ORDER = ("web copy", "web tests", "browser specs", "server sentences", "backend tests", "manual", "README")

# Dated record: its sentences stay, its links into the manual follow the headings.
RECORDS = {"docs/manual/verification-findings.md"}


def area(path: str) -> str | None:
    for pattern, name in AREAS:
        if re.match(pattern, path):
            if name == "docs":
                return "manual" if path.startswith("docs/manual/") else "README"
            return name
    return None


# --- Rule 1: the word and its particle ---------------------------------------------------------------------------------
# 이름표 ends in a vowel and 라벨 in ㄹ, so 으로 never appears and 로 stays.
PARTICLES = {
    "": "", "를": "을", "가": "이", "는": "은", "와": "과", "나": "이나", "든": "이든", "든지": "이든지", "랑": "이랑",
    "와는": "과는", "와도": "과도", "와의": "과의", "나마": "이나마", "야": "이야",
    # the copula
    "다": "이다", "라": "이라", "라고": "이라고", "라는": "이라는", "라도": "이라도", "라면": "이라면", "라서": "이라서",
    "란": "이란", "면": "이면", "며": "이며", "고": "이고", "지만": "이지만", "였다": "이었다", "였습니다": "이었습니다",
    "였던": "이었던", "여야": "이어야", "여도": "이어도", "여서": "이어서", "예요": "이에요",
}
# These attach to both kinds of ending; what follows them belongs to them and not to the word.
SAME = re.compile(
    r"(?:로|의|에|에서|에게|도|만|별|당|마다|까지|부터|대로|보다|처럼|들|뿐|마저|조차)"
    r"(?:에|에서|로|으로|부터|까지)?(?:는|은|도|만|의|를|을|가|이|와|과|나|이나|서|써)?"
    r"|입니다|입니까|이면|이던|이니|이니까|이든|이며|이고|이지|이지만|이므로|이어야|이나|이라고|이라는|이라도|이라면|인|인지|인데|일|일지|임|이다|이었습니다")
# A closing mark between the word and its particle has no sound: `이름표`를, ‘이름표’는, 이름표(불량 종류)를.
CLOSERS = r"(?:[`'\"’”*_>」\]]|</[a-zA-Z]+>)*"
GROUP = r"(?:\([^()\n]{1,60}\))?"
WORD = re.compile(OLD + r"(?P<mark>" + GROUP + CLOSERS + r")(?P<tail>[가-힣]*)")

# --- Rule 2: 붙이다, which goes with a tag and not with 라벨 -------------------------------------------------------------
VERBS = {
    "붙입니다": "지정합니다", "붙인다": "지정한다", "붙이고": "지정하고", "붙이는": "지정하는", "붙이지": "지정하지",
    "붙이기": "지정하기", "붙이면": "지정하면", "붙이십시오": "지정하십시오", "붙이도록": "지정하도록", "붙이며": "지정하며",
    "붙이거나": "지정하거나", "붙여": "지정해", "붙여야": "지정해야", "붙인": "지정한", "붙일": "지정할", "붙였다": "지정했다",
    "붙였습니다": "지정했습니다", "붙여도": "지정해도",
}
PASSIVE = {"붙지": "지정되지", "붙은": "지정된", "붙습니다": "지정됩니다", "붙어": "지정되어", "붙었습니다": "지정되었습니다"}
_ANY = "|".join(sorted(VERBS, key=len, reverse=True))
_ANY_PASSIVE = "|".join(sorted(PASSIVE, key=len, reverse=True))
FAMILIES = (
    ("이름표 붙이기", re.compile(OLD + r" 붙이기(?![가-힣])"), lambda m: NEW + " 지정"),
    ("이름표를 붙이다", re.compile(OLD + r"(" + GROUP + r")를 ((?:나중에|직접|먼저|모두|다시) )?(" + _ANY + r")(?![가-힣])"),
     lambda m: f"{NEW}{m[1]}을 {m[2] or ''}{VERBS[m[3]]}"),
    ("이름표가 붙다", re.compile(OLD + r"가 (" + _ANY_PASSIVE + r")(?![가-힣])"), lambda m: f"{NEW}이 {PASSIVE[m[1]]}"),
    ("붙인 이름표", re.compile(r"(붙인|붙일|붙이는|붙일 수 있는) (?=" + OLD + r")"),
     lambda m: {"붙인": "지정한", "붙일": "지정할", "붙이는": "지정하는", "붙일 수 있는": "지정할 수 있는"}[m[1]] + " "),
    # Same final consonant, so every particle stays.
    ("비교 묶음", re.compile("비교 묶음"), lambda m: "자료 구성"),
)

# --- Rule 3: code that must understand both words ----------------------------------------------------------------------
# People keep typing the old word, and stored conversations keep it.
KEEP = (
    r"라벨\s*(?:을|를)?\s*(?:달|붙)|이름표\s*(?:을|를)?\s*(?:달|붙)",
    r"(?:라벨|이름표)",
    r"/이름표|라벨|불량\s*종류|",
    # The two places that say what the word used to be.
    "← 이름표, 레이블",
    '이전 문서와 기록의 "이름표"입니다.',
)

# --- Rule 4: sentences written by hand ---------------------------------------------------------------------------------
# (path pattern, before, after). Applied before the other rules, wherever the text is found.
EVERYWHERE = r""
COPY = r"web/src/(?!.*\.test\.)"
REPORTS = r"backend/api/v2/report_"
REPORT_TESTS = r"backend/tests/test_(api_v2_report_cover|v2_evaluation_charts)\.py$"
EDITS: tuple[tuple[str, str, str], ...] = (
    # The name of the task is 라벨링; this page also covers boxes and areas.
    (EVERYWHERE, "이름표 기준 안내", "라벨링 기준 안내"),
    # The particle is chosen in the code.
    (COPY, "양품 이름표${ok ? '이므로' : '가 아니므로'}", "양품 라벨${ok ? '이므로' : '이 아니므로'}"),
    # Sentences that read badly after the plain exchange.
    (EVERYWHERE, "불량 영역을 이름표로 정확히 그려 넣고", "불량 영역을 정확히 표시하고"),
    (EVERYWHERE, "이름표의 불량 영역 일부를", "라벨로 표시한 불량 영역 일부를"),
    (EVERYWHERE, "이름표의 영역을 점검", "라벨로 표시한 영역을 점검"),
    (EVERYWHERE, "이름표를 잘못 판단한 사진", "라벨을 잘못 예측한 사진"),
    (r"docs/manual/", "맞추기 전에 본 학습 사진을 이름표하지 않습니다.", "맞추기 전에는 학습 사진에 라벨을 지정하지 않습니다."),
    (r"docs/manual/", "사진 한 장에 이름표 하나를 붙입니다", "사진 한 장에 라벨 하나를 지정합니다"),
    (r"docs/manual/glossary\.md$", "품질 기준을 충족한다고 이름표를 붙인 사진", "품질 기준을 충족해 양품 라벨을 지정한 사진"),
    (r"docs/manual/glossary\.md$", "품질 기준을 벗어났다고 이름표를 붙인 사진", "품질 기준을 벗어나 불량 라벨을 지정한 사진"),
    (r"README\.md$", "이름표, 박스, 마스크를 붙입니다", "라벨, 박스, 마스크를 지정합니다"),
    (r"README\.md$", "이름표, 박스, 마스크를 붙이고", "라벨, 박스, 마스크를 지정하고"),
    # A chip of the interface, not the label of a photo.
    (r"web/README\.md$", "버튼·이름표(중립 칩)", "버튼·칩(중립)"),
    (r"web/src/components/Tag\.tsx$", "이름표: 중립 칩.", "중립 칩."),
    # The glossary comments: the direction of the rule turns round.
    (COPY, "불량 종류      ← 결함 종류, 클래스, 라벨 (분류의 폴더 이름은 이름표).", "불량 종류      ← 결함 종류, 클래스 (분류의 폴더 이름은 라벨)."),
    (COPY, "이름표 내보내기 ← 라벨 내보내기", "라벨           ← 이름표, 레이블 (업계의 말을 따른다. 붙이지 않고 `지정`한다. 일의 이름은 `라벨링`)"),
    (COPY, "태그          ← 라벨, 꼬리표, 표식", "태그          ← 꼬리표, 표식"),
    (COPY, "표 머리와 짧은 배지에서만 `미검` / `과검` 허용.",
     "표 머리와 짧은 배지는 `미검` / `과검`, 제목과 첫 언급은 `놓친 불량(미검)` / `과검출(과검)` 허용."),
    # What a person types: both words are understood.
    (r"backend/assistant/project_creation\.py$", r"(?:양품\s*이름표|normal label)", r"(?:양품\s*(?:라벨|이름표)|normal label)"),
    # 비교 묶음: models whose photos, labels and split are the same.
    (COPY, "modelsLead: '비교 묶음이 같은 모델을", "modelsLead: '자료 구성(사진·라벨·분할)이 같은 모델을"),
    (EVERYWHERE, "해제하면 같은 묶음의 모델을 비교할", "해제하면 자료 구성이 같은 모델을 비교할"),
    (COPY, "'같은 묶음에서 모델을 하나 더 선택하십시오.'", "'자료 구성이 같은 모델을 하나 더 선택하십시오.'"),
    (COPY, "'선택한 모델과 같은 묶음에 비교할 모델이 없습니다.'", "'선택한 모델과 자료 구성이 같은 모델이 없습니다.'"),
    (COPY, "같은 비교 묶음끼리만 비교할", "자료 구성이 같은 모델끼리만 비교할"),
    (COPY, "'같은 비교 묶음에 다른 모델이 없습니다.'", "'자료 구성이 같은 다른 모델이 없습니다.'"),
    (COPY, "같은 비교 묶음인지 확인하지", "자료 구성이 같은지 확인하지"),
    (COPY, "같은 비교 묶음의 모델을 고르십시오", "자료 구성이 같은 모델을 고르십시오"),
    (COPY, "`묶음 ${letter}`", "`구성 ${letter}`"),
    (r"web/", "'묶음 기록 없음'", "'구성 기록 없음'"),
    (r"web/", "'묶음 A'", "'구성 A'"),
    (r"web/", "'묶음 B'", "'구성 B'"),
    # 운영 모델 지정(배포): the title of the dialog and the heading of the manual.
    (r"web/src/messages\.operation\.ts$", "    title: '운영 모델 지정',", "    title: '운영 모델 지정(배포)',"),
    (r"docs/manual/administrator\.md$", "### 운영 모델 지정\n", "### 운영 모델 지정(배포)\n"),
    # 모델이 본 곳(히트맵): the switches.
    (r"(web|docs/manual)/", "모델이 본 곳 표시", "모델이 본 곳(히트맵) 표시"),
    (r"docs/manual/glossary\.md$", "가져오고 내보내는 정답 자료를 뜻합니다. |",
     '가져오고 내보내는 정답 자료를 뜻합니다. 이전 문서와 기록의 "이름표"입니다. |'),
    (r"docs/manual/glossary\.md$", "| 모델이 본 곳 |", "| 모델이 본 곳(히트맵) |"),
    # 놓친 불량(미검), 과검출(과검): titles of figures.
    (r"docs/manual/glossary\.md$", "| 놓친 불량 |", "| 놓친 불량(미검) |"),
    (r"web/src/screens/help/manual\.test\.ts$", "split('| 놓친 불량 |')", "split('| 놓친 불량(미검) |')"),
    (r"docs/manual/glossary\.md$", "| 과검출 |", "| 과검출(과검) |"),
    (r"docs/manual/quality\.md$", "지정 창의 `놓친 불량`에", "지정 창의 `놓친 불량(미검)`에"),
    (r"docs/manual/evaluation-sheet\.md$", "| `놓친 불량 부품` |", "| `놓친 불량(미검) 부품` |"),
    (r"docs/manual/reports\.md$", "‘놓친 불량’(같은 평가", "‘놓친 불량(미검)’(같은 평가"),
    (r"docs/manual/reports\.md$", "‘과검출’, ‘평가 사진’", "‘과검출(과검)’, ‘평가 사진’"),
    (r"web/src/messages\.operation\.ts$", "rowMissed: '놓친 불량',", "rowMissed: '놓친 불량(미검)',"),
    (r"web/src/messages\.operation\.ts$", "rowOvercalls: '과검출',", "rowOvercalls: '과검출(과검)',"),
    (r"web/src/messages\.field\.ts$", "    misses: '놓친 불량',", "    misses: '놓친 불량(미검)',"),
    (r"web/src/messages\.field\.ts$", "    falseRejects: '과검출',", "    falseRejects: '과검출(과검)',"),
    (r"web/src/messages\.evaluation\.ts$", "    missed: '놓친 불량 부품',", "    missed: '놓친 불량(미검) 부품',"),
    (r"web/src/screens/operation/SheetFigures\.test\.tsx$", r"/놓친 불량 부품\s+미측정/", r"/놓친 불량\(미검\) 부품\s+미측정/"),
    (r"web/e2e-http/missed-counts\.spec\.ts$", "'rowheader', { name: '놓친 불량', exact", "'rowheader', { name: '놓친 불량(미검)', exact"),
    (REPORTS, 'Kpi("놓친 불량",', 'Kpi("놓친 불량(미검)",'),
    (REPORTS, 'Kpi("과검출",', 'Kpi("과검출(과검)",'),
    (REPORTS, 'Kpi("놓친 불량 부품",', 'Kpi("놓친 불량(미검) 부품",'),
    (REPORT_TESTS, """re.search(r'k-label">놓친 불량</p>""", """re.search(r'k-label">놓친 불량\\(미검\\)</p>"""),
    (REPORT_TESTS, '("놓친 불량", "평가 재검률", "과검출", "평가 사진")', '("놓친 불량(미검)", "평가 재검률", "과검출(과검)", "평가 사진")'),
    (REPORT_TESTS, 'k-label">놓친 불량</p>', 'k-label">놓친 불량(미검)</p>'),
    (REPORT_TESTS, 'k-label">과검출</p>', 'k-label">과검출(과검)</p>'),
    (REPORT_TESTS, 'k.label == "과검출"', 'k.label == "과검출(과검)"'),
    (REPORT_TESTS, 'kpi["놓친 불량"]', 'kpi["놓친 불량(미검)"]'),
    (REPORT_TESTS, 'kpi["과검출"]', 'kpi["과검출(과검)"]'),
    (REPORT_TESTS, 'unknown.kpis}["놓친 불량"]', 'unknown.kpis}["놓친 불량(미검)"]'),
)
# Pages that carry the trade's word in their own rows.
NOT_BESIDE = {"docs/manual/glossary.md"}

# --- Rule 5: the trade's word beside ours, once on a manual page ---------------------------------------------------------
BESIDE = (("놓친 불량", "미검"), ("과검출", "과검"))
# Not text a reader reads first: code, links and pictures, headings, tags, words quoted from a screen.
_SKIP = re.compile(r"`[^`\n]*`|!?\[[^\]\n]*\]\([^)\n]*\)|^#.*$|<[^>\n]+>|‘[^’\n]*’", re.M)


def beside(text: str) -> str:
    fences = [m.span() for m in re.finditer(r"^```.*?^```", text, re.M | re.S)]
    for word, trade in BESIDE:
        skip = [m.span() for m in _SKIP.finditer(text)] + fences
        found = [m for m in re.finditer(re.escape(word) + r"(\(" + trade + r"\))?", text)
                 if not any(a <= m.start() < b for a, b in skip)
                 and (m[1] or text[m.end():m.end() + 1] != ")")  # not a bracket inside a bracket
                 and text[m.end():m.end() + 3] != " 정정"]  # the name of another figure
        for n, m in reversed(list(enumerate(found))):
            text = text[:m.start()] + (f"{word}({trade})" if n == 0 else word) + text[m.end():]
        fences = [m.span() for m in re.finditer(r"^```.*?^```", text, re.M | re.S)]
    return text


# --- One text ----------------------------------------------------------------------------------------------------------
def words(text: str, left: list | None = None, families: Counter | None = None) -> str:
    """Rules 1 to 3. Places that are not in the tables stay and go to `left` as (offset, reason)."""
    held: list[str] = []

    def hold(m):
        held.append(m[0])
        return f"\x00{len(held) - 1}\x00"

    for literal in KEEP:
        text = re.sub(re.escape(literal), hold, text)
    for name, pattern, change in FAMILIES:
        text, n = pattern.subn(change, text)
        if families is not None and n:
            families[name] += n

    def word(m):
        mark, tail = m["mark"], m["tail"]
        if tail == "" and text[m.end():m.end() + 2] == "${" and re.match(r"\$\{[^}]*['\"](?:가|를|는|와|나|이므로|라)", text[m.end():]):
            reason = "the particle is chosen in the code"
        elif re.match(r"\s*\((?:\?:)?[가-힣]\|", text[m.end():]):
            reason = "the particle is a choice in a pattern"
        elif tail in PARTICLES:
            return NEW + mark + PARTICLES[tail]
        elif SAME.fullmatch(tail):
            return NEW + mark + tail
        elif mark and not re.search(r"[)]", mark):
            reason = f"unknown ending after a mark: {tail}"
        else:
            reason = f"unknown ending: {tail}"
        if left is not None:
            left.append((m.start(), reason))
        return m[0]

    text = WORD.sub(word, text)
    return re.sub("\x00(\\d+)\x00", lambda m: held[int(m[1])], text)


def anchors(text: str) -> str:
    """Links into the manual follow the headings, which follow the same rules (a space is a hyphen in a link)."""
    def link(m):
        return "#" + words(m[1].replace("-", " ")).replace(" ", "-")
    text = re.sub(r"#([\w가-힣-]*" + OLD + r"[\w가-힣-]*)", link, text)
    text = re.sub(r"(['\"/])((?:[\w가-힣]+-)+" + OLD + r"(?:-[\w가-힣]+)*|" + OLD + r"(?:-[\w가-힣]+)+)(?=['\"])",
                  lambda m: m[1] + words(m[2].replace("-", " ")).replace(" ", "-"), text)
    return re.sub(r"([#'\"])운영-모델-지정(?=[)\s'\"`]|$)", r"\1운영-모델-지정배포", text)


def convert(path: str, text: str, left: list | None = None, families: Counter | None = None, used: Counter | None = None) -> str:
    if path in RECORDS:
        return anchors(text)
    for n, (where, before, after) in enumerate(EDITS):
        if re.match(where, path) and before in text:
            if used is not None:
                used[n] += text.count(before)
            text = text.replace(before, after)
    text = words(anchors(text), left, families)
    if path.startswith("docs/manual/") and path not in NOT_BESIDE:
        text = beside(text)
    return text


# --- The tree ----------------------------------------------------------------------------------------------------------
def tracked(root: Path) -> list[str]:
    out = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], check=True, capture_output=True).stdout
    return sorted(p for p in out.decode("utf-8").split("\0") if p)


def read(path: Path) -> str:
    with open(path, encoding="utf-8", newline="") as file:  # keep the line ends
        return file.read()


def is_comment(line: str, path: str) -> bool:
    head = line.lstrip()
    if path.endswith((".py", ".sh", ".yml", ".yaml", ".toml")):
        return head.startswith("#")
    return head.startswith(("*", "//", "/*", "{/*")) and not path.endswith(".md")


def sentences(line: str) -> list[str]:
    return re.split(r"(?<=[.?!])\s+", line.strip())


def changes(path: str, before: str, after: str):
    """(line, comment?, sentence before, sentence after)"""
    for n, (a, b) in enumerate(zip(before.split("\n"), after.split("\n"), strict=True), 1):
        if a == b:
            continue
        x, y = sentences(a), sentences(b)
        pairs = list(zip(x, y)) if len(x) == len(y) else [(a.strip(), b.strip())]
        for old, new in pairs:
            if old != new:
                yield n, is_comment(a, path), old, new


def run(root: Path, apply=False, summary=False, only=None, out=print) -> int:
    counts, files, families, used = {}, Counter(), Counter(), Counter()
    left: list[str] = []
    for path in tracked(root):
        name = area(path)
        file = root / path
        if name is None or (only and name not in only) or file.suffix not in TEXT or file.is_symlink() or not file.is_file():
            continue
        try:
            before = read(file)
        except UnicodeDecodeError:
            left.append(f"{path}: not UTF-8")
            continue
        missed: list = []
        after = convert(path, before, missed, families, used)
        if missed:
            left += [f"{path}:{n}: {line.strip()[:200]}" for n, line in enumerate(after.split("\n"), 1)
                     if any(OLD in s for s in [re.sub("|".join(map(re.escape, KEEP)), "", line)])]
        if after == before:
            continue
        files[name] += 1
        tally = counts.setdefault(name, Counter())
        shown = False
        for n, comment, old, new in changes(path, before, after):
            tally["comment" if comment else "sentence"] += 1
            if not summary:
                if not shown:
                    out(f"\n== {path} [{name}]")
                    shown = True
                out(f"{n}{' (comment)' if comment else ''}\n  - {old}\n  + {new}")
        if apply:
            with open(file, "w", encoding="utf-8", newline="") as sink:
                sink.write(after)
    out(f"\n{'written' if apply else 'would change'}:")
    for name in ORDER:
        if name in counts:
            out(f"  {name}: {files[name]} files, {counts[name]['sentence']} sentences, {counts[name]['comment']} comment lines")
    out(f"  all: {sum(files.values())} files, {sum(c['sentence'] for c in counts.values())} sentences, "
        f"{sum(c['comment'] for c in counts.values())} comment lines")
    if families:
        out("families: " + ", ".join(f"{k} {v}" for k, v in families.items()))
    if counts and EDITS and not only:
        out(f"sentences written by hand: {len(used)} of {len(EDITS)} found, {sum(used.values())} places")
        for n, (_, before, _) in enumerate(EDITS):
            if n not in used:
                out(f"  not found (changed on the trunk?): {before}")
    if left:
        out(f"left for a hand ({len(left)}):")
        for line in left:
            out(f"  {line}")
    return 3 if left else 0


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true", help="write nothing and print every changed sentence")
    mode.add_argument("--apply", action="store_true", help="write the files")
    parser.add_argument("--summary", action="store_true", help="print only the counts and what is left")
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--area", action="append", choices=ORDER, help="only this area (repeatable)")
    args = parser.parse_args(argv)
    return run(args.root, apply=args.apply, summary=args.summary, only=args.area)


if __name__ == "__main__":
    sys.exit(main())
