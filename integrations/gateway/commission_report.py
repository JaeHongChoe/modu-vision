"""One site-neutral record rendered twice, without logs, identifiers or secret-file hashes."""
from dataclasses import dataclass
from datetime import datetime, timezone
from hashlib import sha256
from html import escape
from importlib import metadata
import math
from pathlib import Path
import platform
from statistics import median
import time

HERE = Path(__file__).resolve().parent
TITLE = "라인 시운전 기록"
RESULTS = {"pass": "통과", "fail": "실패", "warn": "경고", "skip": "해당 없음", "pending": "미실시"}
# Fixed: what no commissioning run proves. The first line is the one a signature most easily overlooks.
NOT_TESTED = [
    "정상 운전 프로그램이 결과·오류 워드와 응답 번호를 처리하는 방식. 시운전은 시운전 전용 PLC 프로그램으로 "
    "진행하므로, 정상 운전 프로그램이 오류가 0이 아닌 결과와 응답 번호가 다른 결과를 합격으로 보지 않는지는 "
    "따로 확인해야 합니다.",
    "실제 배출·분류 동작",
    "한 부품에서 서로 다른 부품 코드가 읽히는 경우와 한 부품의 사진 두 장",
    "검사 서버 중단과 응답 지연",
    "통신선 단선과 PLC 전원 차단",
    "하드웨어 트리거 신호의 펄스 폭과 카메라 입력의 최소 펄스 폭",
]


def code_files():
    """Every .py file of the installed gateway, collector and line SDK, by folder and relative path."""
    import modu_line
    roots = [("gateway", HERE), ("collector", HERE.parent / "collector"),
             ("modu_line", Path(modu_line.__file__).resolve().parent)]
    for label, root in roots:
        for path in sorted(root.rglob("*.py")):
            relative = path.relative_to(root)
            if "__pycache__" in relative.parts or (label == "gateway" and relative.parts[0] == "modu_line"):
                continue
            yield f"{label}/{relative.as_posix()}", path


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def summary(values):
    if not values:
        return "측정값 없음"
    p95 = sorted(values)[math.ceil(.95 * len(values)) - 1]
    return f"중앙값 {median(values):.1f} ms　·　95백분위수 {p95:.1f} ms　·　최대 {max(values):.1f} ms"


@dataclass
class Step:
    name: str
    status: str = "pending"
    detail: str = ""
    elapsed: float | None = None

    def finish(self, detail, elapsed=None, status="pass"):
        self.status, self.detail, self.elapsed = status, detail, elapsed


class Report:
    def __init__(self, expected, simulated=False):
        self.expected = expected
        self.start = time.monotonic()
        self.origin = "모의 장치 시험 · 실물 검증 전" if simulated else "현장 시운전 · 입회 확인 필요"
        self.facts = [("시작 시각 (UTC)", datetime.now(timezone.utc).isoformat(timespec="seconds")),
                      ("실행 환경", f"{platform.system()} · Python {platform.python_version()}")]
        self.hashes = {}
        self.checks = []
        self.clock_cycles = 0  # camera clock cycles before the trials; never reference parts
        self.repeats = 0       # photos of a part taken again; the line of the part has the reason of each
        self.doctor = Step("사전 점검")
        self.window = Step("서버 시운전 기간과 게이트웨이 시운전 모드")
        self.ready = Step("시운전 허가와 대기 확인")
        self.parts = [Step(f"기준 부품 {i} · {v}") for i, v in enumerate(expected, 1)]
        self.loss = Step("PLC 하트비트 중단")
        self.restart = Step("검사 중 게이트웨이 재시작")
        self.code = Step("코드를 읽을 수 없는 부품")
        self.mqtt = Step("MQTT 수신 대조")
        self.restore = Step("서비스와 대기 상태 복구")
        self.steps = [self.doctor, self.window, self.ready, *self.parts, self.loss, self.restart, self.code,
                      self.mqtt, self.restore]
        self.active = self.doctor

    def describe(self, ctx, station, maintenance, run=None):
        config, camera = ctx.config, ctx.camera["camera"]
        self.facts += [("PLC 통신 / 점검 연결", f"{config.mode} / {maintenance}"),
                       ("카메라 / 부품 코드", f'{camera["kind"]} / {config.part_code or "미사용"}'),
                       ("부품 기한 / 하트비트 감시", f"{config.deadline:g} s / {config.watchdog:g} s")]
        names = ["pymodbus", "asyncua", "zxing-cpp", "paho-mqtt", "pillow"]
        self.facts.append(("설치 버전", " · ".join(f"{name} {metadata.version(name)}" for name in names)))
        if run:
            self.facts.append(("시운전 실행 번호", run))
        for path in (ctx.site_path, ctx.camera_path, station):
            self.hashes[path.name] = digest(path)
        for name, path in code_files():
            self.hashes[name] = digest(path)

    def program(self, number):
        """The program number the PLC shows with its results. Only recorded: nothing depends on it yet."""
        fact = ("PLC 프로그램 번호", str(number) if number else "없음(0)")
        if fact not in self.facts:   # a second number means that the program changed during the run
            self.facts.append(fact)

    @property
    def passed(self):
        return all(s.status in ("pass", "skip", "warn") for s in self.steps)

    def sections(self):
        samples = [step.elapsed for step in self.parts if step.elapsed is not None]
        overall = "통과" if self.passed else "실패 · 미실시 항목도 확인하십시오."
        if self.passed and any(v == "경고" for _, v in self.checks):
            overall += " · 점검 경고 확인 필요"
        if self.repeats:
            overall += f" · 다시 촬영 {self.repeats}회"
        yield "시험 조건", ("항목", "기록"), [
            ("종합", overall), *self.facts,
            ("전체 소요 시간", f"{time.monotonic() - self.start:.1f} s"),
            ("카메라 시각 확인", f"{self.clock_cycles}회"),
            (f"트리거부터 결과까지 ({len(samples)}/{len(self.parts)}건)", summary(samples))]
        yield "단계별 결과", ("항목", "확인", "관찰 내용", "시간 (ms)"), [
            (s.name, RESULTS[s.status], s.detail or "—", f"{s.elapsed:.1f}" if s.elapsed is not None else "—")
            for s in self.steps]
        if self.checks:
            yield "사전 점검 내역", ("점검 항목", "확인"), self.checks
        yield "시험하지 않은 항목", ("번호", "항목"), [(str(i), text) for i, text in enumerate(NOT_TESTED, 1)]
        if self.hashes:
            yield "설정과 실행 파일", ("파일", "SHA-256"), list(self.hashes.items())

    def write(self, folder):
        # The caller reserves a new directory before the first equipment action.
        md = [f"# {TITLE}", self.origin]
        page = [STYLE, f"<h1>{TITLE}</h1><p class=origin>{self.origin}</p>"]
        for heading, headers, rows in self.sections():
            md += [f"## {heading}", "| " + " | ".join(headers) + " |\n|" + "---|" * len(headers)
                   + "".join("\n| " + " | ".join(row) + " |" for row in rows)]
            page.append(f"<h2>{heading}</h2><table><thead><tr>" +
                        "".join(f"<th>{escape(h)}</th>" for h in headers) + "</tr></thead><tbody>")
            for row in rows:
                page.append("<tr>" + "".join(f"<td>{escape(value)}</td>" for value in row) + "</tr>")
            page.append("</tbody></table>")
        note = ("시간은 시운전 요청부터 PLC에서 결과를 읽을 때까지 측정했습니다. "
                "통계는 기준 부품만 포함합니다. 상태 워드 순서는 응답 번호 / 검사 중 / 결과 / 오류입니다. "
                "부품 기한이 되면 PLC는 다음 값을 읽습니다. "
                "서버가 기한 안에 불합격으로 답했으면 기록이 아직 디스크에 저장되지 않았더라도 불합격과 오류 0입니다. "
                "합격으로 답했지만 그 기록이 아직 저장되지 않았으면 재검과 오류 3입니다. "
                "기한까지 서버의 답이 없으면 재검과 오류 3입니다. "
                "시운전 기록만으로 자동 합격이나 출하를 승인하지 마십시오.")
        signatures = ["PLC 기종 / 펌웨어 ______________________________",
                      "카메라 기종 / 펌웨어 ___________________________",
                      "설비 담당자 ____________________　날짜 ____________",
                      "품질 담당자 ____________________　날짜 ____________",
                      "입회자 ________________________　날짜 ____________"]
        md += [note, "## 입회 확인", *signatures]
        page += [f"<p>{note}</p><section><h2>입회 확인</h2>", *(f"<p>{v}</p>" for v in signatures), "</section>"]
        for ext, text in (("md", "\n\n".join(md)), ("html", "\n".join(page) + "</body></html>")):
            with (folder / f"commission.{ext}").open("x", encoding="utf-8") as stream:
                stream.write(text + "\n")


STYLE = """<!doctype html><html lang="ko"><meta charset="utf-8"><title>라인 시운전 기록</title>
<style>
@page{size:A4;margin:13mm}
body{font:14px/1.45 system-ui,sans-serif;color:#172e40;max-width:980px;margin:2em auto;padding:0 1em}
h1{margin:0;border-bottom:3px solid #14586b}h2{font-size:1.15em;margin:1.2em 0 .4em;break-after:avoid}
.origin{font-weight:bold;color:#14586b}table{width:100%;border-collapse:collapse}
th,td{padding:.33em .6em;border:1px solid #99b0ba;text-align:left;overflow-wrap:anywhere}
th{background:#e9f0f3}td:first-child{width:25%}tr,section{break-inside:avoid}
section p{margin:1.8em 0}@media print{body{font-size:9pt;margin:0;padding:0}thead{display:table-header-group}}
</style><body>"""
