// 생성 파일입니다. 직접 고치지 말고 다음으로 다시 만드십시오:
//   python -m backend.api.v2.report_sample web/src/api/fake/sampleReport.ts
// 서버의 보고서 서식에 합성 숫자를 넣은 견본입니다 (backend/api/v2/report_sample.py).
export const SAMPLE_MODEL_REPORT_HTML = String.raw`<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>모델 결과 보고서</title><style>
:root{--bg:#fff;--surface:#f6f7f9;--text:#15181e;--text-2:#444a55;--text-3:#626976;--line:#c5c9d1;--line-soft:#e2e4e9;
--accent:#1d5fd0;--pass:#16794a;--pass-bg:#e5f4ec;--review:#8f5a07;--review-bg:#fdf1d9;--fail:#b42318;--fail-bg:#fce8e6;
--miss:#a21d24;--none:#9aa1ad;--muted:#626976;--pattern:rgba(255,255,255,.75);color-scheme:light}
@media screen and (prefers-color-scheme:dark){:root{--bg:#101216;--surface:#181b20;--text:#eceef2;--text-2:#b9bec8;
--text-3:#939aa7;--line:#414853;--line-soft:#2b3038;--accent:#5b9bff;--pass:#4cc38a;--pass-bg:#12301f;--review:#e0a53a;
--review-bg:#3a2b10;--fail:#f2766b;--fail-bg:#3a1a17;--miss:#ff8f86;--none:#6b7280;--muted:#939aa7;
--pattern:rgba(16,18,22,.7);color-scheme:dark}}
*{box-sizing:border-box}
body{margin:2rem auto;max-width:1150px;padding:0 1rem;background:var(--bg);color:var(--text);
font:14px/1.5 'Pretendard','Apple SD Gothic Neo','Malgun Gothic','Noto Sans KR','Noto Sans CJK KR',system-ui,sans-serif}
h1{font-size:1.6rem;margin:.1rem 0 0}h2{margin-top:1.6rem;font-size:1.15rem}
table{border-collapse:collapse;width:100%;margin:.6rem 0}
td,th{padding:.42rem;text-align:left;border:1px solid var(--line);vertical-align:top;overflow-wrap:anywhere}
th{background:var(--surface)}td img{width:auto;max-width:110px;max-height:82px;display:block;margin-top:.3rem}
.screen-note{margin:0 auto 1rem;padding:.6rem .8rem;border:1px solid var(--line);border-left:4px solid var(--accent);
background:var(--surface);color:var(--text-2);font-size:.9rem}
.cover{margin:0 auto 2rem;padding:0}
.doc-head{display:flex;justify-content:space-between;gap:1rem;align-items:flex-end;border-bottom:2px solid var(--text);
padding-bottom:.5rem}
.eyebrow{margin:0;color:var(--text-3);font-size:.8rem;letter-spacing:.02em}
.doc-id{display:grid;grid-template-columns:auto auto;gap:.1rem .6rem;margin:0;font-size:.8rem}
.doc-id dt{color:var(--text-3)}.doc-id dd{margin:0;font-variant-numeric:tabular-nums;text-align:right}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:.5rem;margin:.8rem 0}
@media print,screen and (min-width:761px){.kpis:has(>:nth-child(5)){grid-template-columns:repeat(5,minmax(0,1fr))}}
.kpi{border:1px solid var(--line);border-top:4px solid var(--muted);padding:.45rem .6rem;background:var(--bg)}
.kpi p{margin:0;word-break:keep-all;overflow-wrap:anywhere}.k-label{font-size:.78rem;color:var(--text-2);font-weight:600}
.k-value{font-size:1.45rem;font-weight:700;font-variant-numeric:tabular-nums;line-height:1.25}
.k-detail{font-size:.72rem;color:var(--text-3);line-height:1.35}
.t-pass{border-top-color:var(--pass)}.t-fail{border-top-color:var(--fail)}.t-review{border-top-color:var(--review)}
.t-fail .k-value{color:var(--fail)}
.cover-grid{display:grid;grid-template-columns:1.15fr 1fr;gap:.8rem}
.cover-grid h2,.sign h2{font-size:.95rem;margin:.2rem 0 .3rem;padding-bottom:.2rem;border-bottom:1px solid var(--line)}
.cover-grid dl{display:grid;grid-template-columns:minmax(5.6rem,max-content) minmax(0,1fr);word-break:keep-all;gap:.18rem .5rem;margin:0;font-size:.8rem}
.cover-grid dt{color:var(--text-3);font-weight:600}.cover-grid dd{margin:0;overflow-wrap:anywhere}
.basis{border:1px solid var(--line);border-left:4px solid var(--muted);padding:.4rem .6rem}
.basis.t-pass{border-left-color:var(--pass)}.basis.t-review{border-left-color:var(--review)}
.basis.t-fail{border-left-color:var(--fail)}
.basis .status{word-break:keep-all;overflow-wrap:anywhere;margin:.1rem 0 .4rem;font-weight:700;font-size:.85rem}
.figures{display:grid;grid-template-columns:1fr 1fr;gap:.8rem;margin-top:.7rem}
.figure{margin:0;border:1px solid var(--line-soft);padding:.4rem .5rem}
figcaption{font-size:.82rem;font-weight:700}.f-no{color:var(--text-3);font-weight:600}
.f-note{word-break:keep-all;margin:.1rem 0 0;font-size:.7rem;color:var(--text-3)}
.legend{display:flex;flex-wrap:wrap;gap:.15rem .7rem;list-style:none;margin:.25rem 0 0;padding:0;font-size:.72rem;
color:var(--text-2)}
.legend li{display:flex;align-items:center;gap:.25rem}
.sw{display:inline-block;width:.7rem;height:.7rem;border:1px solid var(--line)}
.sw.c-review{background:repeating-linear-gradient(135deg,var(--review) 0 2px,var(--review-bg) 2px 4px)}
.sw.c-fail{background:repeating-linear-gradient(45deg,var(--fail) 0 2px,var(--fail-bg) 2px 4px)}
.chart{display:block;width:100%;height:auto;overflow:visible}
.chart text{font-family:inherit;fill:var(--text-2)}.chart .label{font-size:11px;fill:var(--text)}
.chart .value{font-size:10.5px;font-weight:600;fill:var(--text);paint-order:stroke;stroke:var(--bg);stroke-width:2px}.chart .tick{font-size:9.5px;fill:var(--text-3)}
.chart .axis-title{font-size:10px;fill:var(--text-2)}
.chart .grid{stroke:var(--line-soft);stroke-width:1}.chart .axis{stroke:var(--line);stroke-width:1}
.chart .mark{stroke:var(--text);stroke-width:2}
.chart .hit{fill:transparent}.chart .bar:focus{outline:none}.chart .bar:focus .hit,.chart .bar:hover .hit{fill:var(--surface)}
.chart .bar:focus-visible .hit{stroke:var(--accent);stroke-width:1.5}
.s-pass{fill:var(--pass)}.s-miss{fill:var(--miss)}.s-none{fill:var(--none)}.s-accent{fill:var(--accent)}
.s-muted{fill:var(--muted)}.s-review{stroke:var(--review);stroke-width:.8}.s-fail{stroke:var(--fail);stroke-width:.8}
.pb-review{fill:var(--review-bg)}.pb-fail{fill:var(--fail-bg)}
.chart .p-line{stroke:var(--review);stroke-width:1.3}.chart pattern[id$=fail] .p-line{stroke:var(--fail)}
.c-pass{background:var(--pass)}.c-miss{background:var(--miss)}.c-none{background:var(--none)}
.c-accent{background:var(--accent)}.c-muted{background:var(--muted)}
.sw.c-mark{width:3px;height:.85rem;border:0;background:var(--text)}
.notes{margin:.5rem 0 0;padding-left:1.1rem;font-size:.72rem;color:var(--text-2)}
.sign{margin-top:.7rem}
.sign-table{margin:.2rem 0;table-layout:fixed}.sign-table th,.sign-table td{height:2.1rem;font-size:.78rem;padding:.25rem .4rem}
.sign-table thead th{height:auto;text-align:center}.sign-table th[scope=row]{width:3.4rem;text-align:center}
.sign-note{margin:.2rem 0 0;font-size:.7rem;color:var(--text-3)}
.detail-title{margin-top:2.5rem;padding-top:.6rem;border-top:2px solid var(--text);font-size:1.3rem}
@media screen{
.k-label,.doc-id,.cover-grid dl,.basis .status,figcaption{font-size:.9rem}
.k-detail,.legend,.f-note,.sign-note,.notes{font-size:.82rem}
}
@media screen and (max-width:760px){
.cover-grid,.figures{grid-template-columns:minmax(0,1fr)}
.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}
.doc-head{flex-wrap:wrap}
}
@page{size:A4;margin:12mm 12mm 14mm}
@media print{
:root{--bg:#fff;--surface:#f3f4f6;--text:#000;--text-2:#333;--text-3:#555;--line:#9aa1ad;--line-soft:#d6d9de;
--pass:#16794a;--pass-bg:#e5f4ec;--review:#8f5a07;--review-bg:#fdf1d9;--fail:#b42318;--fail-bg:#fce8e6;--miss:#a21d24;
--muted:#626976;color-scheme:light}
html,body{-webkit-print-color-adjust:exact;print-color-adjust:exact}
html{font-size:13.5px}.sign-table th,.sign-table td{height:2.8rem}.sign-table thead th{height:auto}
body{margin:0;padding:0 1px;max-width:none;font-size:9pt}
.screen-note{display:none}
.cover{max-width:none;margin:0;break-after:page;page-break-after:always}
.kpi,.figure,.basis,.sign{break-inside:avoid}
/* The two-person history and current inspection region can leave no room for the signatures.
   Keep all facts and the same type size on longer covers. */
.cover:has(.facts dt:nth-of-type(10)){
  .cover-grid{grid-template-columns:1.5fr 1fr}
  .cover-grid dl{gap:.1rem .45rem;line-height:1.3}
  .notes{line-height:1.3}
  .kpis{margin:.4rem 0}
  .figures,.sign{margin-top:.4rem}
  .sign-table tbody :is(th,td){height:2.25rem}
}
h2{break-after:avoid}thead{display:table-header-group}tr{break-inside:avoid}
.detail tbody tr:nth-last-child(-n+3):not(:last-child){break-after:avoid}
table{margin-bottom:.8rem}td,th{padding:.2rem}td img{max-height:64px}
.detail-title{margin-top:0;border-top:0}
}
@page{@bottom-center{content:"문서 번호 RPT-0A1B2C3D4E · " counter(page) " / " counter(pages);font-size:8pt;color:#555}}</style></head><body><p class="screen-note">인쇄(Ctrl+P, macOS는 ⌘P)에서 A4와 ‘PDF로 저장’을 고르십시오. 첫 쪽은 서명용 요약, 다음 쪽부터 상세 기록입니다.</p><section class="cover" aria-labelledby="cover-title"><header class="doc-head"><div><p class="eyebrow">모두비전 · 모델 결과 보고서</p><h1 id="cover-title">모델 결과 보고서</h1></div><dl class="doc-id"><dt>문서 번호</dt><dd>RPT-0A1B2C3D4E</dd><dt>생성 시각</dt><dd>2026-12-12 14:05</dd></dl></header><section class="kpis" aria-label="핵심 수치"><div class="kpi t-pass"><p class="k-label">놓친 불량</p><p class="k-value">0장</p><p class="k-detail">불량 사진 36장 중 · 자동 합격 보류 전 판정</p></div><div class="kpi t-review"><p class="k-label">재검률</p><p class="k-value">63.5%</p><p class="k-detail">재검 61장 / 평가 96장 · 현장 표본 확인 전</p></div><div class="kpi t-muted"><p class="k-label">과검출</p><p class="k-value">2장</p><p class="k-detail">양품을 불합격으로 판정한 사진</p></div><div class="kpi t-muted"><p class="k-label">평가 사진</p><p class="k-value">96장</p><p class="k-detail">학습·모델 선택과 분리된 시험 사진</p></div></section><div class="cover-grid"><section class="facts" aria-labelledby="facts-title"><h2 id="facts-title">요약</h2><dl><dt>대상</dt><dd>연습 프로젝트 · 부품 외관 · 양품/불량 분류 · 빠른 분류 · 2026-12-10 09:30 · 번호 d9a32e</dd><dt>기간</dt><dd>모델 생성 2026-12-10 09:30 ~ 보고서 생성 2026-12-12 14:05</dd><dt>운영 모델</dt><dd>이 모델이 현재 운영 모델입니다. 지정 품질 담당 (quality), 2026-12-10 10:12, 사유: 시험 사진에서 놓친 불량 없음.</dd><dt>판정 기준</dt><dd>양품 확신도 42% 이상은 합격 후보 · 불량 확신도 42% 이상은 불합격 후보 · 해당 기준 미만은 재검</dd><dt>집계 근거</dt><dd>학습·모델 선택과 분리된 시험 사진 96장 (학습 384 · 검증 96 · 시험 96장)</dd></dl></section><section class="basis t-review" aria-labelledby="basis-title"><h2 id="basis-title">자동 합격 근거</h2><p class="status">보류 — 모델이 양품으로 본 사진도 사람이 확인합니다.</p><dl><dt>적용 규칙</dt><dd>저장 평가 기준 충족</dd><dt>저장 평가</dt><dd>비교 불량 사진 36장 중 놓친 불량 0장</dd><dt>현장 확인</dt><dd>확인한 불량 부품 41개 중 놓친 불량 0개 · 불량을 놓치는 비율 목표 5% · 놓칠 수 있는 비율의 상한(95% 신뢰) 7.1%</dd><dt>보류 사유</dt><dd>현재 근거로는 불량을 놓칠 위험이 목표 이내라고 확인할 수 없습니다.</dd></dl></section></div><section class="figures" aria-label="그래프"><figure class="figure"><figcaption><span class="f-no">그림 1.</span> 정답별 운영 판정 구성 · 표본 확인 전</figcaption><ul class="legend"><li><span class="sw c-pass" aria-hidden="true"></span>합격</li><li><span class="sw c-review" aria-hidden="true"></span>재검</li><li><span class="sw c-fail" aria-hidden="true"></span>불합격</li><li><span class="sw c-miss" aria-hidden="true"></span>놓친 불량 (합격)</li></ul><svg class="chart" viewBox="0 0 360 102" role="group" aria-label="정답별 운영 판정 구성 · 표본 확인 전" xmlns="http://www.w3.org/2000/svg"><defs><pattern id="h1-review" width="6" height="6" patternUnits="userSpaceOnUse"><rect width="6" height="6" class="pb-review"/><path d="M-1 7 L7 -1 M-1 1 L1 -1 M5 7 L7 5" class="p-line"/></pattern><pattern id="h1-fail" width="5" height="5" patternUnits="userSpaceOnUse"><rect width="5" height="5" class="pb-fail"/><path d="M0 0 L5 5 M5 0 L0 5" class="p-line"/></pattern></defs><line x1="100.0" x2="100.0" y1="6" y2="68" class="grid"/><text x="100.0" y="80" class="tick" text-anchor="middle">0</text><line x1="165.3" x2="165.3" y1="6" y2="68" class="grid"/><text x="165.3" y="80" class="tick" text-anchor="middle">20</text><line x1="230.7" x2="230.7" y1="6" y2="68" class="grid"/><text x="230.7" y="80" class="tick" text-anchor="middle">40</text><line x1="296.0" x2="296.0" y1="6" y2="68" class="grid"/><text x="296.0" y="80" class="tick" text-anchor="middle">60</text><line x1="100" x2="296" y1="68" y2="68" class="axis"/><text x="198.0" y="95" class="axis-title" text-anchor="middle">사진 수 (장)</text><g class="bar" tabindex="0" role="img" aria-label="양품 사진: 60장"><title>양품 사진: 60장</title><rect x="0" y="9" width="360" height="30" class="hit"/><text x="94" y="26" class="label" text-anchor="end">양품 사진</text><rect x="100.0" y="15" width="189.5" height="16" class="s-review" fill="url(#h1-review)"/><rect x="289.5" y="15" width="6.5" height="16" class="s-fail" fill="url(#h1-fail)"/><text x="300.0" y="27" class="value">60장</text></g><g class="bar" tabindex="0" role="img" aria-label="불량 사진: 36장"><title>불량 사진: 36장</title><rect x="0" y="39" width="360" height="30" class="hit"/><text x="94" y="56" class="label" text-anchor="end">불량 사진</text><rect x="100.0" y="45" width="9.8" height="16" class="s-review" fill="url(#h1-review)"/><rect x="109.8" y="45" width="107.8" height="16" class="s-fail" fill="url(#h1-fail)"/><text x="221.6" y="57" class="value">36장</text></g></svg><p class=f-note>불량 사진 막대의 진한 빨강이 합격으로 빠져나간 불량입니다.</p></figure><figure class="figure"><figcaption><span class="f-no">그림 2.</span> 확인한 불량과 놓친 불량</figcaption><ul class="legend"><li><span class="sw c-pass" aria-hidden="true"></span>막은 불량</li><li><span class="sw c-miss" aria-hidden="true"></span>놓친 불량</li></ul><svg class="chart" viewBox="0 0 360 102" role="group" aria-label="확인한 불량과 놓친 불량" xmlns="http://www.w3.org/2000/svg"><defs><pattern id="h2-review" width="6" height="6" patternUnits="userSpaceOnUse"><rect width="6" height="6" class="pb-review"/><path d="M-1 7 L7 -1 M-1 1 L1 -1 M5 7 L7 5" class="p-line"/></pattern><pattern id="h2-fail" width="5" height="5" patternUnits="userSpaceOnUse"><rect width="5" height="5" class="pb-fail"/><path d="M0 0 L5 5 M5 0 L0 5" class="p-line"/></pattern></defs><line x1="100.0" x2="100.0" y1="6" y2="68" class="grid"/><text x="100.0" y="80" class="tick" text-anchor="middle">0%</text><line x1="139.2" x2="139.2" y1="6" y2="68" class="grid"/><text x="139.2" y="80" class="tick" text-anchor="middle">20%</text><line x1="178.4" x2="178.4" y1="6" y2="68" class="grid"/><text x="178.4" y="80" class="tick" text-anchor="middle">40%</text><line x1="217.6" x2="217.6" y1="6" y2="68" class="grid"/><text x="217.6" y="80" class="tick" text-anchor="middle">60%</text><line x1="256.8" x2="256.8" y1="6" y2="68" class="grid"/><text x="256.8" y="80" class="tick" text-anchor="middle">80%</text><line x1="296.0" x2="296.0" y1="6" y2="68" class="grid"/><text x="296.0" y="80" class="tick" text-anchor="middle">100%</text><line x1="100" x2="296" y1="68" y2="68" class="axis"/><text x="198.0" y="95" class="axis-title" text-anchor="middle">확인한 불량 중 비율 (%)</text><g class="bar" tabindex="0" role="img" aria-label="저장 평가 불량: 사진 36장"><title>저장 평가 불량: 사진 36장</title><rect x="0" y="9" width="360" height="30" class="hit"/><text x="94" y="26" class="label" text-anchor="end">저장 평가 불량</text><rect x="100.0" y="15" width="196.0" height="16" class="s-pass"/><text x="302.0" y="27" class="value">사진 36장</text></g><g class="bar" tabindex="0" role="img" aria-label="현장 확인 불량: 부품 41개"><title>현장 확인 불량: 부품 41개</title><rect x="0" y="39" width="360" height="30" class="hit"/><text x="94" y="56" class="label" text-anchor="end">현장 확인 불량</text><rect x="100.0" y="45" width="196.0" height="16" class="s-pass"/><text x="302.0" y="57" class="value">부품 41개</text></g></svg><p class=f-note>저장 평가는 불량 사진, 현장 확인은 불량 부품으로 셉니다. 이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다.</p></figure></section><section class="sign" aria-labelledby="sign-title"><h2 id="sign-title">확인 및 승인</h2><table class="sign-table"><thead><tr><th scope="col">구분</th><th scope="col">소속</th><th scope="col">성명</th><th scope="col">서명</th><th scope="col">일자</th></tr></thead><tbody><tr><th scope="row">작성</th><td></td><td></td><td></td><td></td></tr><tr><th scope="row">검토</th><td></td><td></td><td></td><td></td></tr><tr><th scope="row">승인</th><td></td><td></td><td></td><td></td></tr></tbody></table><p class="sign-note">서명자는 위 수치가 같은 문서 번호의 상세 기록과 일치함을 확인합니다. 자동 합격 기준과 예외 허용 여부를 함께 확인하십시오. 자동 합격은 모든 불량의 검출을 보증하지 않습니다.</p></section></section><main class="detail" aria-labelledby="detail-title"><h2 class="detail-title" id="detail-title">상세 기록 · 모델 결과 보고서</h2><h2>보고서 정보</h2><table><thead><tr><th scope="col">항목</th><th scope="col">내용</th></tr></thead><tbody><tr><td>프로젝트</td><td>연습 프로젝트 · 부품 외관</td></tr><tr><td>모델</td><td>빠른 분류 · 2026-12-10 09:30 · 번호 d9a32e</td></tr><tr><td>보고서 생성 시각</td><td>2026-12-12 14:05</td></tr><tr><td>재검 집계 범위</td><td>현장에서 표본으로 확인하는 합격·불합격 후보는 재검 수에 포함하지 않습니다.</td></tr></tbody></table><h2>불량 종류별 집계</h2><table><thead><tr><th scope="col">종류</th><th scope="col">항목</th><th scope="col">값</th></tr></thead><tbody><tr><td>불량</td><td>정답 사진</td><td>36</td></tr><tr><td>불량</td><td>맞게 분류</td><td>36</td></tr></tbody></table><h2>사진별 결과</h2><table><thead><tr><th scope="col">사진</th><th scope="col">정답</th><th scope="col">모델 분류</th><th scope="col">기준값 판정</th><th scope="col">운영 판정 (표본 확인 전)</th><th scope="col">찾지 못한 위치 수</th><th scope="col">잘못 찾은 위치 수</th></tr></thead><tbody><tr><td>part-001.png</td><td>불량</td><td>불량</td><td>불합격</td><td>불합격</td><td>—</td><td>—</td></tr><tr><td>part-002.png</td><td>불량</td><td>불량</td><td>불합격</td><td>불합격</td><td>—</td><td>—</td></tr><tr><td>part-003.png</td><td>불량</td><td>불량</td><td>불합격</td><td>불합격</td><td>—</td><td>—</td></tr><tr><td>part-004.png</td><td>불량</td><td>불량</td><td>불합격</td><td>불합격</td><td>—</td><td>—</td></tr><tr><td>part-005.png</td><td>불량</td><td>불량</td><td>불합격</td><td>불합격</td><td>—</td><td>—</td></tr></tbody></table></main></body></html>`;

export const SAMPLE_INSPECTION_REPORT_HTML = String.raw`<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>현장 검사 보고서</title><style>
:root{--bg:#fff;--surface:#f6f7f9;--text:#15181e;--text-2:#444a55;--text-3:#626976;--line:#c5c9d1;--line-soft:#e2e4e9;
--accent:#1d5fd0;--pass:#16794a;--pass-bg:#e5f4ec;--review:#8f5a07;--review-bg:#fdf1d9;--fail:#b42318;--fail-bg:#fce8e6;
--miss:#a21d24;--none:#9aa1ad;--muted:#626976;--pattern:rgba(255,255,255,.75);color-scheme:light}
@media screen and (prefers-color-scheme:dark){:root{--bg:#101216;--surface:#181b20;--text:#eceef2;--text-2:#b9bec8;
--text-3:#939aa7;--line:#414853;--line-soft:#2b3038;--accent:#5b9bff;--pass:#4cc38a;--pass-bg:#12301f;--review:#e0a53a;
--review-bg:#3a2b10;--fail:#f2766b;--fail-bg:#3a1a17;--miss:#ff8f86;--none:#6b7280;--muted:#939aa7;
--pattern:rgba(16,18,22,.7);color-scheme:dark}}
*{box-sizing:border-box}
body{margin:2rem auto;max-width:1150px;padding:0 1rem;background:var(--bg);color:var(--text);
font:14px/1.5 'Pretendard','Apple SD Gothic Neo','Malgun Gothic','Noto Sans KR','Noto Sans CJK KR',system-ui,sans-serif}
h1{font-size:1.6rem;margin:.1rem 0 0}h2{margin-top:1.6rem;font-size:1.15rem}
table{border-collapse:collapse;width:100%;margin:.6rem 0}
td,th{padding:.42rem;text-align:left;border:1px solid var(--line);vertical-align:top;overflow-wrap:anywhere}
th{background:var(--surface)}td img{width:auto;max-width:110px;max-height:82px;display:block;margin-top:.3rem}
.screen-note{margin:0 auto 1rem;padding:.6rem .8rem;border:1px solid var(--line);border-left:4px solid var(--accent);
background:var(--surface);color:var(--text-2);font-size:.9rem}
.cover{margin:0 auto 2rem;padding:0}
.doc-head{display:flex;justify-content:space-between;gap:1rem;align-items:flex-end;border-bottom:2px solid var(--text);
padding-bottom:.5rem}
.eyebrow{margin:0;color:var(--text-3);font-size:.8rem;letter-spacing:.02em}
.doc-id{display:grid;grid-template-columns:auto auto;gap:.1rem .6rem;margin:0;font-size:.8rem}
.doc-id dt{color:var(--text-3)}.doc-id dd{margin:0;font-variant-numeric:tabular-nums;text-align:right}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:.5rem;margin:.8rem 0}
@media print,screen and (min-width:761px){.kpis:has(>:nth-child(5)){grid-template-columns:repeat(5,minmax(0,1fr))}}
.kpi{border:1px solid var(--line);border-top:4px solid var(--muted);padding:.45rem .6rem;background:var(--bg)}
.kpi p{margin:0;word-break:keep-all;overflow-wrap:anywhere}.k-label{font-size:.78rem;color:var(--text-2);font-weight:600}
.k-value{font-size:1.45rem;font-weight:700;font-variant-numeric:tabular-nums;line-height:1.25}
.k-detail{font-size:.72rem;color:var(--text-3);line-height:1.35}
.t-pass{border-top-color:var(--pass)}.t-fail{border-top-color:var(--fail)}.t-review{border-top-color:var(--review)}
.t-fail .k-value{color:var(--fail)}
.cover-grid{display:grid;grid-template-columns:1.15fr 1fr;gap:.8rem}
.cover-grid h2,.sign h2{font-size:.95rem;margin:.2rem 0 .3rem;padding-bottom:.2rem;border-bottom:1px solid var(--line)}
.cover-grid dl{display:grid;grid-template-columns:minmax(5.6rem,max-content) minmax(0,1fr);word-break:keep-all;gap:.18rem .5rem;margin:0;font-size:.8rem}
.cover-grid dt{color:var(--text-3);font-weight:600}.cover-grid dd{margin:0;overflow-wrap:anywhere}
.basis{border:1px solid var(--line);border-left:4px solid var(--muted);padding:.4rem .6rem}
.basis.t-pass{border-left-color:var(--pass)}.basis.t-review{border-left-color:var(--review)}
.basis.t-fail{border-left-color:var(--fail)}
.basis .status{word-break:keep-all;overflow-wrap:anywhere;margin:.1rem 0 .4rem;font-weight:700;font-size:.85rem}
.figures{display:grid;grid-template-columns:1fr 1fr;gap:.8rem;margin-top:.7rem}
.figure{margin:0;border:1px solid var(--line-soft);padding:.4rem .5rem}
figcaption{font-size:.82rem;font-weight:700}.f-no{color:var(--text-3);font-weight:600}
.f-note{word-break:keep-all;margin:.1rem 0 0;font-size:.7rem;color:var(--text-3)}
.legend{display:flex;flex-wrap:wrap;gap:.15rem .7rem;list-style:none;margin:.25rem 0 0;padding:0;font-size:.72rem;
color:var(--text-2)}
.legend li{display:flex;align-items:center;gap:.25rem}
.sw{display:inline-block;width:.7rem;height:.7rem;border:1px solid var(--line)}
.sw.c-review{background:repeating-linear-gradient(135deg,var(--review) 0 2px,var(--review-bg) 2px 4px)}
.sw.c-fail{background:repeating-linear-gradient(45deg,var(--fail) 0 2px,var(--fail-bg) 2px 4px)}
.chart{display:block;width:100%;height:auto;overflow:visible}
.chart text{font-family:inherit;fill:var(--text-2)}.chart .label{font-size:11px;fill:var(--text)}
.chart .value{font-size:10.5px;font-weight:600;fill:var(--text);paint-order:stroke;stroke:var(--bg);stroke-width:2px}.chart .tick{font-size:9.5px;fill:var(--text-3)}
.chart .axis-title{font-size:10px;fill:var(--text-2)}
.chart .grid{stroke:var(--line-soft);stroke-width:1}.chart .axis{stroke:var(--line);stroke-width:1}
.chart .mark{stroke:var(--text);stroke-width:2}
.chart .hit{fill:transparent}.chart .bar:focus{outline:none}.chart .bar:focus .hit,.chart .bar:hover .hit{fill:var(--surface)}
.chart .bar:focus-visible .hit{stroke:var(--accent);stroke-width:1.5}
.s-pass{fill:var(--pass)}.s-miss{fill:var(--miss)}.s-none{fill:var(--none)}.s-accent{fill:var(--accent)}
.s-muted{fill:var(--muted)}.s-review{stroke:var(--review);stroke-width:.8}.s-fail{stroke:var(--fail);stroke-width:.8}
.pb-review{fill:var(--review-bg)}.pb-fail{fill:var(--fail-bg)}
.chart .p-line{stroke:var(--review);stroke-width:1.3}.chart pattern[id$=fail] .p-line{stroke:var(--fail)}
.c-pass{background:var(--pass)}.c-miss{background:var(--miss)}.c-none{background:var(--none)}
.c-accent{background:var(--accent)}.c-muted{background:var(--muted)}
.sw.c-mark{width:3px;height:.85rem;border:0;background:var(--text)}
.notes{margin:.5rem 0 0;padding-left:1.1rem;font-size:.72rem;color:var(--text-2)}
.sign{margin-top:.7rem}
.sign-table{margin:.2rem 0;table-layout:fixed}.sign-table th,.sign-table td{height:2.1rem;font-size:.78rem;padding:.25rem .4rem}
.sign-table thead th{height:auto;text-align:center}.sign-table th[scope=row]{width:3.4rem;text-align:center}
.sign-note{margin:.2rem 0 0;font-size:.7rem;color:var(--text-3)}
.detail-title{margin-top:2.5rem;padding-top:.6rem;border-top:2px solid var(--text);font-size:1.3rem}
@media screen{
.k-label,.doc-id,.cover-grid dl,.basis .status,figcaption{font-size:.9rem}
.k-detail,.legend,.f-note,.sign-note,.notes{font-size:.82rem}
}
@media screen and (max-width:760px){
.cover-grid,.figures{grid-template-columns:minmax(0,1fr)}
.kpis{grid-template-columns:repeat(2,minmax(0,1fr))}
.doc-head{flex-wrap:wrap}
}
@page{size:A4;margin:12mm 12mm 14mm}
@media print{
:root{--bg:#fff;--surface:#f3f4f6;--text:#000;--text-2:#333;--text-3:#555;--line:#9aa1ad;--line-soft:#d6d9de;
--pass:#16794a;--pass-bg:#e5f4ec;--review:#8f5a07;--review-bg:#fdf1d9;--fail:#b42318;--fail-bg:#fce8e6;--miss:#a21d24;
--muted:#626976;color-scheme:light}
html,body{-webkit-print-color-adjust:exact;print-color-adjust:exact}
html{font-size:13.5px}.sign-table th,.sign-table td{height:2.8rem}.sign-table thead th{height:auto}
body{margin:0;padding:0 1px;max-width:none;font-size:9pt}
.screen-note{display:none}
.cover{max-width:none;margin:0;break-after:page;page-break-after:always}
.kpi,.figure,.basis,.sign{break-inside:avoid}
/* The two-person history and current inspection region can leave no room for the signatures.
   Keep all facts and the same type size on longer covers. */
.cover:has(.facts dt:nth-of-type(10)){
  .cover-grid{grid-template-columns:1.5fr 1fr}
  .cover-grid dl{gap:.1rem .45rem;line-height:1.3}
  .notes{line-height:1.3}
  .kpis{margin:.4rem 0}
  .figures,.sign{margin-top:.4rem}
  .sign-table tbody :is(th,td){height:2.25rem}
}
h2{break-after:avoid}thead{display:table-header-group}tr{break-inside:avoid}
.detail tbody tr:nth-last-child(-n+3):not(:last-child){break-after:avoid}
table{margin-bottom:.8rem}td,th{padding:.2rem}td img{max-height:64px}
.detail-title{margin-top:0;border-top:0}
}
@page{@bottom-center{content:"문서 번호 RPT-5F6A7B8C9D · " counter(page) " / " counter(pages);font-size:8pt;color:#555}}</style></head><body><p class="screen-note">인쇄(Ctrl+P, macOS는 ⌘P)에서 A4와 ‘PDF로 저장’을 고르십시오. 첫 쪽은 서명용 요약, 다음 쪽부터 상세 기록입니다.</p><section class="cover" aria-labelledby="cover-title"><header class="doc-head"><div><p class="eyebrow">모두비전 · 현장 검사 보고서</p><h1 id="cover-title">현장 검사 보고서</h1></div><dl class="doc-id"><dt>문서 번호</dt><dd>RPT-5F6A7B8C9D</dd><dt>생성 시각</dt><dd>2026-12-12 14:05</dd></dl></header><section class="kpis" aria-label="핵심 수치"><div class="kpi t-fail"><p class="k-label">놓친 불량 정정</p><p class="k-value">1장</p><p class="k-detail">자동 합격을 사람이 불합격으로 고친 사진</p></div><div class="kpi t-review"><p class="k-label">재검률</p><p class="k-value">18.4%</p><p class="k-detail">자동 판정 재검 35장 / 처리 190장 · 확인 대기 4장</p></div><div class="kpi t-muted"><p class="k-label">모델 판단과 다르게 합격</p><p class="k-value">2장</p><p class="k-detail">모델이 불합격으로 본 사진을 사람이 합격으로 판정</p></div><div class="kpi t-muted"><p class="k-label">확인 없이 자동 합격</p><p class="k-value">140장</p><p class="k-detail">사람이 보지 않은 사진의 불량 여부는 알 수 없습니다</p></div></section><div class="cover-grid"><section class="facts" aria-labelledby="facts-title"><h2 id="facts-title">요약</h2><dl><dt>대상</dt><dd>연습 프로젝트 · 부품 외관 · 양품/불량 분류 · 폴더 검사 · 2026-12-11 08:00 · 사진 190장</dd><dt>기간</dt><dd>2026-12-11 08:00 ~ 2026-12-11 17:42</dd><dt>운영 모델</dt><dd>빠른 분류 · 2026-12-10 09:30 · 번호 d9a32e — 검사를 접수할 때의 운영 모델입니다.</dd><dt>합격 보류</dt><dd>모델 판단대로였다면 놓쳤을 불량 3장</dd><dt>모델 판단과 다르게 합격</dt><dd>사진 번호 3, 4</dd><dt>판정 기준</dt><dd>양품 확신도 42% 이상은 합격 후보 · 불량 확신도 42% 이상은 불합격 후보 · 해당 기준 미만은 재검 (검사 접수 때 저장한 값)</dd><dt>검토자</dt><dd>검사 작업자 1 (inspector1), 검사 작업자 2 (inspector2)</dd></dl></section><section class="basis t-pass" aria-labelledby="basis-title"><h2 id="basis-title">자동 합격 근거</h2><p class="status">허용 — 모델이 양품으로 본 사진을 사람 확인 없이 합격으로 처리합니다. 무작위 표본 확인은 계속합니다.</p><dl><dt>적용 시점</dt><dd>접수 시점의 기준입니다. 자동 합격과 표본 확인에는 각 사진을 판정할 당시의 설정을 적용합니다.</dd><dt>적용 규칙</dt><dd>저장 평가 기준 충족</dd><dt>저장 평가</dt><dd>비교 불량 사진 36장 중 놓친 불량 0장</dd><dt>현장 확인</dt><dd>불량을 놓치는 비율 목표 충족</dd><dt>불량을 놓치는 비율 목표</dt><dd>5%</dd></dl></section></div><section class="figures" aria-label="그래프"><figure class="figure"><figcaption><span class="f-no">그림 1.</span> 자동 판정과 현재 판정의 구성</figcaption><ul class="legend"><li><span class="sw c-pass" aria-hidden="true"></span>합격</li><li><span class="sw c-review" aria-hidden="true"></span>재검</li><li><span class="sw c-fail" aria-hidden="true"></span>불합격</li></ul><svg class="chart" viewBox="0 0 360 102" role="group" aria-label="자동 판정과 현재 판정의 구성" xmlns="http://www.w3.org/2000/svg"><defs><pattern id="h1-review" width="6" height="6" patternUnits="userSpaceOnUse"><rect width="6" height="6" class="pb-review"/><path d="M-1 7 L7 -1 M-1 1 L1 -1 M5 7 L7 5" class="p-line"/></pattern><pattern id="h1-fail" width="5" height="5" patternUnits="userSpaceOnUse"><rect width="5" height="5" class="pb-fail"/><path d="M0 0 L5 5 M5 0 L0 5" class="p-line"/></pattern></defs><line x1="100.0" x2="100.0" y1="6" y2="68" class="grid"/><text x="100.0" y="80" class="tick" text-anchor="middle">0</text><line x1="149.0" x2="149.0" y1="6" y2="68" class="grid"/><text x="149.0" y="80" class="tick" text-anchor="middle">50</text><line x1="198.0" x2="198.0" y1="6" y2="68" class="grid"/><text x="198.0" y="80" class="tick" text-anchor="middle">100</text><line x1="247.0" x2="247.0" y1="6" y2="68" class="grid"/><text x="247.0" y="80" class="tick" text-anchor="middle">150</text><line x1="296.0" x2="296.0" y1="6" y2="68" class="grid"/><text x="296.0" y="80" class="tick" text-anchor="middle">200</text><line x1="100" x2="296" y1="68" y2="68" class="axis"/><text x="198.0" y="95" class="axis-title" text-anchor="middle">사진 수 (장)</text><g class="bar" tabindex="0" role="img" aria-label="자동 판정: 190장"><title>자동 판정: 190장</title><rect x="0" y="9" width="360" height="30" class="hit"/><text x="94" y="26" class="label" text-anchor="end">자동 판정</text><rect x="100.0" y="15" width="138.2" height="16" class="s-pass"/><rect x="238.2" y="15" width="34.3" height="16" class="s-review" fill="url(#h1-review)"/><rect x="272.5" y="15" width="13.7" height="16" class="s-fail" fill="url(#h1-fail)"/><text x="290.2" y="27" class="value">190장</text></g><g class="bar" tabindex="0" role="img" aria-label="현재 판정: 190장"><title>현재 판정: 190장</title><rect x="0" y="39" width="360" height="30" class="hit"/><text x="94" y="56" class="label" text-anchor="end">현재 판정</text><rect x="100.0" y="45" width="160.7" height="16" class="s-pass"/><rect x="260.7" y="45" width="3.9" height="16" class="s-review" fill="url(#h1-review)"/><rect x="264.6" y="45" width="21.6" height="16" class="s-fail" fill="url(#h1-fail)"/><text x="290.2" y="57" class="value">190장</text></g></svg></figure><figure class="figure"><figcaption><span class="f-no">그림 2.</span> 사람 확인 결과</figcaption><ul class="legend"><li><span class="sw c-accent" aria-hidden="true"></span>확인 후 유지</li><li><span class="sw c-miss" aria-hidden="true"></span>놓친 불량 정정</li><li><span class="sw c-muted" aria-hidden="true"></span>불합격 → 합격</li><li><span class="sw c-pass" aria-hidden="true"></span>재검 → 합격</li><li><span class="sw c-fail" aria-hidden="true"></span>재검 → 불합격</li><li><span class="sw c-review" aria-hidden="true"></span>확인 대기</li><li><span class="sw c-none" aria-hidden="true"></span>확인 없이 합격</li></ul><svg class="chart" viewBox="0 0 360 203" role="group" aria-label="사람 확인 결과" xmlns="http://www.w3.org/2000/svg"><defs><pattern id="h2-review" width="6" height="6" patternUnits="userSpaceOnUse"><rect width="6" height="6" class="pb-review"/><path d="M-1 7 L7 -1 M-1 1 L1 -1 M5 7 L7 5" class="p-line"/></pattern><pattern id="h2-fail" width="5" height="5" patternUnits="userSpaceOnUse"><rect width="5" height="5" class="pb-fail"/><path d="M0 0 L5 5 M5 0 L0 5" class="p-line"/></pattern></defs><line x1="100.0" x2="100.0" y1="6" y2="169" class="grid"/><text x="100.0" y="181" class="tick" text-anchor="middle">0</text><line x1="165.3" x2="165.3" y1="6" y2="169" class="grid"/><text x="165.3" y="181" class="tick" text-anchor="middle">50</text><line x1="230.7" x2="230.7" y1="6" y2="169" class="grid"/><text x="230.7" y="181" class="tick" text-anchor="middle">100</text><line x1="296.0" x2="296.0" y1="6" y2="169" class="grid"/><text x="296.0" y="181" class="tick" text-anchor="middle">150</text><line x1="100" x2="296" y1="169" y2="169" class="axis"/><text x="198.0" y="196" class="axis-title" text-anchor="middle">사진 수 (장)</text><g class="bar" tabindex="0" role="img" aria-label="확인 후 유지: 자동 판정 유지 12장"><title>확인 후 유지: 자동 판정 유지 12장</title><rect x="0" y="9" width="360" height="23" class="hit"/><text x="94" y="26" class="label" text-anchor="end">확인 후 유지</text><rect x="100.0" y="15" width="15.7" height="16" class="s-accent"/><text x="119.7" y="27" class="value">12장</text></g><g class="bar" tabindex="0" role="img" aria-label="놓친 불량 정정: 자동 합격 → 불합격 1장"><title>놓친 불량 정정: 자동 합격 → 불합격 1장</title><rect x="0" y="32" width="360" height="23" class="hit"/><text x="94" y="49" class="label" text-anchor="end">놓친 불량 정정</text><rect x="100.0" y="38" width="1.5" height="16" class="s-miss"/><text x="105.5" y="50" class="value">1장</text></g><g class="bar" tabindex="0" role="img" aria-label="불합격 → 합격: 자동 불합격 → 합격 2장"><title>불합격 → 합격: 자동 불합격 → 합격 2장</title><rect x="0" y="55" width="360" height="23" class="hit"/><text x="94" y="72" class="label" text-anchor="end">불합격 → 합격</text><rect x="100.0" y="61" width="2.6" height="16" class="s-muted"/><text x="106.6" y="73" class="value">2장</text></g><g class="bar" tabindex="0" role="img" aria-label="재검 → 합격: 재검 → 합격 22장"><title>재검 → 합격: 재검 → 합격 22장</title><rect x="0" y="78" width="360" height="23" class="hit"/><text x="94" y="95" class="label" text-anchor="end">재검 → 합격</text><rect x="100.0" y="84" width="28.7" height="16" class="s-pass"/><text x="132.7" y="96" class="value">22장</text></g><g class="bar" tabindex="0" role="img" aria-label="재검 → 불합격: 재검 → 불합격 9장"><title>재검 → 불합격: 재검 → 불합격 9장</title><rect x="0" y="101" width="360" height="23" class="hit"/><text x="94" y="118" class="label" text-anchor="end">재검 → 불합격</text><rect x="100.0" y="107" width="11.8" height="16" class="s-fail" fill="url(#h2-fail)"/><text x="115.8" y="119" class="value">9장</text></g><g class="bar" tabindex="0" role="img" aria-label="확인 대기: 확인 대기 4장"><title>확인 대기: 확인 대기 4장</title><rect x="0" y="124" width="360" height="23" class="hit"/><text x="94" y="141" class="label" text-anchor="end">확인 대기</text><rect x="100.0" y="130" width="5.2" height="16" class="s-review" fill="url(#h2-review)"/><text x="109.2" y="142" class="value">4장</text></g><g class="bar" tabindex="0" role="img" aria-label="확인 없이 합격: 확인 없이 자동 합격 140장"><title>확인 없이 합격: 확인 없이 자동 합격 140장</title><rect x="0" y="147" width="360" height="23" class="hit"/><text x="94" y="164" class="label" text-anchor="end">확인 없이 합격</text><rect x="100.0" y="153" width="182.9" height="16" class="s-none"/><text x="286.9" y="165" class="value">140장</text></g></svg><p class=f-note>자동 판정과 사람이 확정한 판정을 비교합니다. 전체 사진에 독립 정답은 없습니다.</p></figure></section><ul class=notes><li>현장 검사에는 독립 정답이 없습니다. 놓친 불량 정정은 사람이 본 사진에서만 셀 수 있습니다.</li><li>사람 확인 없이 자동 합격한 140장은 표본 확인 외에는 다시 보지 않았습니다.</li></ul><section class="sign" aria-labelledby="sign-title"><h2 id="sign-title">확인 및 승인</h2><table class="sign-table"><thead><tr><th scope="col">구분</th><th scope="col">소속</th><th scope="col">성명</th><th scope="col">서명</th><th scope="col">일자</th></tr></thead><tbody><tr><th scope="row">작성</th><td></td><td></td><td></td><td></td></tr><tr><th scope="row">검토</th><td></td><td></td><td></td><td></td></tr><tr><th scope="row">승인</th><td></td><td></td><td></td><td></td></tr></tbody></table><p class="sign-note">서명자는 위 수치가 같은 문서 번호의 상세 기록과 일치함을 확인합니다. 자동 합격 기준과 예외 허용 여부를 함께 확인하십시오. 자동 합격은 모든 불량의 검출을 보증하지 않습니다.</p></section></section><main class="detail" aria-labelledby="detail-title"><h2 class="detail-title" id="detail-title">상세 기록 · 현장 검사 보고서</h2><h2>보고서 정보</h2><table><thead><tr><th scope="col">항목</th><th scope="col">내용</th></tr></thead><tbody><tr><td>프로젝트</td><td>연습 프로젝트 · 부품 외관</td></tr><tr><td>검사 사진</td><td>190</td></tr><tr><td>놓친 불량 정정</td><td>1</td></tr></tbody></table><h2>사진별 판정</h2><table><thead><tr><th scope="col">번호</th><th scope="col">사진</th><th scope="col">자동 판정</th><th scope="col">현재 판정</th></tr></thead><tbody><tr><td>1</td><td>line-0001.png</td><td>합격</td><td>불합격</td></tr><tr><td>2</td><td>line-0002.png</td><td>재검</td><td>합격</td></tr><tr><td>3</td><td>line-0003.png</td><td>불합격</td><td>합격</td></tr><tr><td>4</td><td>line-0004.png</td><td>불합격</td><td>합격</td></tr></tbody></table></main></body></html>`;
