import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';
import { describe, expect, it } from 'vitest';
import { firstGuide } from './messages.help';
import { copyResult } from './messages.inspect';
import { lifecycle } from './messages.lifecycle';
import { book } from './messages.labelQuality';
import { result2 } from './messages.result2';

/**
 * 사용 설명서(docs/manual)에 `따옴표`로 인용한 화면 문구가 제품 문구(src/messages*.ts와 모델 이름표)에 있는지 기계적으로 대조한다.
 *
 * - 굵은 이름을 쓰는 쪽(BOLD_NAMES)에서는 단추와 화면의 이름을 **굵게** 적고 회색 칸에는 키만 둔다. 굵은 글자를 `따옴표`와 똑같이 대조한다.
 * - 한글이 들어간 인용만 본다. 영문 식별자·명령·키 이름은 화면 문구가 아니다.
 * - 설명서의 자리표시(N, n, M, K, H, P, ○○, 숫자, 14:02 같은 시각, …)는 제품 문구의 `${…}` 자리에 맞춘다.
 *   제품 문구의 `${…}` 자리는 설명서의 아무 글자에나 맞는다 (이름표·사람 이름처럼 화면이 채우는 값).
 * - `A → B`는 화면 이동 경로라서 이름 하나씩 따로 찾는다.
 * - 화면 문구가 아닌 인용(서버 출력, 예시 값)은 아래 NOT_SCREEN에 까닭과 함께 둔다.
 */

const SRC = join(__dirname);
const REPO = join(__dirname, '..', '..');
const MANUAL = join(REPO, 'docs', 'manual');

/** 대조하지 않는 문서: 날짜가 박힌 대조 기록이라 당시 문구를 그대로 인용한다 */
const SKIP_DOCS = new Set(['verification-findings.md']);

/** 화면의 이름을 **굵게** 적는 쪽. 이 쪽의 굵은 글자는 모두 화면 문구이며, 강조에는 굵은 글자를 쓰지 않는다. */
const BOLD_NAMES = new Set(['README.md', 'inspector.md', 'inspector-details.md']);

/** 화면 문구가 아닌 인용 → 까닭. 설명서에서 사라지면 이 목록에서도 지운다 (아래 시험이 확인한다). */
const NOT_SCREEN: Record<string, string> = {
  'MV_DATA=/기존/경로 deploy/backup 백업파일.tar.gz': '서버 명령',
  'curl --fail --cacert "$MV_DATA/tls/server.crt" https://<서버 주소>/health': '서버 명령',
  '사용자:암호@': '주소 형식의 예',
  '--camera-env 경로': '점검 명령의 선택 항목',
  '/data/검사 사진/{trigger}/frame.jpg': '설정 경로의 예',
  양품: '폴더 이름의 예 (분류의 이름표)',
  불량: '폴더 이름의 예 (분류의 이름표)',
  '굵은 글자': '표기 방법의 설명',
  '회색 칸': '표기 방법의 설명',
};

/**
 * 서버가 만들어 보이는 문구(화면에 그대로 나오는 서버 메시지, 복원 명령의 출력) → 그 문구가 있는 서버 파일.
 * 파일 안의 문자열(f-문자열의 {…}는 자리)과 대조한다.
 */
const FROM_SERVER: Record<string, string> = {
  '백업하는 동안 파일이 계속 바뀌거나 없어졌습니다': 'backend/team_restore.py',
  '받은 사진의 판정이 끝나지 않습니다': 'backend/api/v2/operations_status.py',
  '다른 프로젝트의 라인': 'backend/api/v2/operations_status.py',
  '(보존 …)': 'backend/api/v2/live_copies.py',
  '등록 폴더의 이름표 미리보기': 'backend/assistant/label_preview.py',
  '실물을 확인한 사람이 직접 기록해야 합니다': 'backend/assistant/decision_preview.py',
  '라인 응답 기록을 읽을 수 없습니다.': 'backend/api/v2/line_response.py',
  '요청 기한(초)': 'backend/api/v2/line_response.py',
  '가정한 기한(초)': 'backend/api/v2/line_response.py',
  '응답 시간(ms)': 'backend/api/v2/line_response.py',
  '빠졌을 수 있는 구간': 'backend/api/v2/line_response.py',
  '부품 직접 확인': 'backend/api/v2/decision_records.py',
  '첫 확인자의 이름과 의견 표시 여부': 'backend/api/v2/decision_records.py',
  '표시하지 않음': 'backend/api/v2/review_claims.py',
  '표시했거나 확인할 수 없음': 'backend/api/v2/review_claims.py',
  '판정 당시 검사 영역(현재: …)': 'backend/api/v2/inspection.py',
  '지금 합격으로 내보내지 않는 이유': 'backend/api/v2/pass_stops.py',
  '같은 사진에 합격이 아니라는 사람의 판정이 있습니다.': 'backend/api/v2/pass_stops.py',
  '등록 해제한 폴더의 합격 사본': 'backend/api/v2/alert_mail.py',
  합격에서_옮김: 'backend/api/v2/live_copies.py',
  '판정별 복사 폴더가 응답하지 않습니다': 'backend/api/v2/live_copies.py',
  '카메라 시각 확인': 'integrations/gateway/commission_report.py',
  '학습 분할의 사진만 선택하십시오.': 'backend/api/v2/synthetic_previews.py',
  '등록 폴더의 이름표 적용': 'backend/assistant/label_preview.py',
  '놓친 불량 정정': 'backend/api/v2/report_cover.py',
  '확인 없이 자동 합격': 'backend/api/v2/report_cover.py',
  '모델 판단과 다르게 합격': 'backend/api/v2/report_cover.py',
  '평가 사진의 재검': 'backend/api/v2/report_tables.py',
  '독립 시험 불량은 29장이며 최소 30장이 필요합니다.': 'backend/api/v2/designation.py',
  '독립 시험 불량은 30장이며 같은 부품을 한 번씩 세면 1건입니다. 최소 30건이 필요합니다.':
    'backend/api/v2/designation.py',
  '저장 평가를 같은 시험 사진으로 현재 판정 기준에서 다시 계산했습니다.':
    'backend/api/v2/designation.py',
  '합격 보류 · 재검 필요': 'backend/api/v2/report_tables.py',
  '두 사람 확인 이력': 'backend/api/v2/report_tables.py',
  '동의 후 되돌림': 'backend/api/v2/report_tables.py',
  '당시 판정': 'backend/api/v2/pass_stops.py',
  '문자열 정확도': 'backend/api/v2/report_cover.py',
  '편집 거리': 'backend/api/v2/report_cover.py',
  '재설정 필요': 'backend/team_restore.py',
  '이 데이터 폴더를 쓰는 서버가 이미 실행 중입니다': 'backend/server_lock.py',
  '변화 감지가 이 입력의 사진 200장이 평가 사진과 같은 범위에 있는지 확인하는 중이어서 자동 합격을 보류합니다':
    'backend/api/v2/decision_reasons.py',
  '데이터 디스크의 여유 공간이 부족합니다.': 'backend/api/v2/lifecycle.py',
  '아직 판정하지 않은 사진이 있어 보고서를 만들 수 없습니다.': 'backend/api/v2/report_access.py',
  '저장된 평가를 읽지 못해 놓친 불량을 확인하지 못했습니다': 'backend/api/v2/missed_evidence.py',
  '<프로젝트 ID> 일치 · 사진 N · 이름표 M · 모델 K · 판정 P · 모델 해시 H개':
    'backend/team_restore.py',
  '작업 중단 처리 · <작업 번호>': 'backend/team_restore.py',
  '장치 예약 해제 · N건': 'backend/team_restore.py',
  '재확인 필요 · <폴더 이름> · <경로>': 'backend/team_restore.py',
  '재확인 필요 · 검사 출력 사본 보관 기한 · ...': 'backend/team_restore.py',
  '재확인 필요 · 구형 백업에는 수량과 해시 비교 기준이 없습니다.': 'backend/team_restore.py',
  '<프로젝트 ID> 열림 · ...': 'backend/team_restore.py',
  '결정 기록 파일의 해시 기록이 없습니다. 원본과 대조하십시오.': 'backend/team_restore.py',
  '재확인 필요 · 복원한 결정 기록 파일 SHA-256 불일치': 'backend/team_restore.py',
  '재확인 필요 · ... 불일치': 'backend/team_restore.py',
  '재확인 필요 · 검사 기록과 감사 기록의 비교 기준이 없는 이전 형식의 백업입니다.':
    'backend/team_restore.py',
  '재확인 필요 · 기록 저장소 SHA-256 불일치 · <파일>': 'backend/team_restore.py',
  '계정과 권한 일치 · 계정 N개 · ...': 'backend/team_restore.py',
  '관리자 계정 · <로그인 아이디> · 원래 서버의 관리자와 같은지 확인하십시오.':
    'backend/team_restore.py',
  '비교한 항목 · ...': 'backend/team_restore.py',
  '비교하지 않은 항목 · ...': 'backend/team_restore.py',
  '재확인 필요 · 계정·권한 비교 기준이 없는 이전 형식의 백업입니다.': 'backend/team_restore.py',
  '재확인 필요 · 계정·권한 불일치': 'backend/team_restore.py',
  '로그인 초기화 · ...': 'backend/team_restore.py',
  '접근 권한 확인 · ...': 'backend/restored_access.py',
  '회수하지 않은 라인 키 · ...': 'backend/restored_access.py',
  '계정 · ...': 'backend/restored_access.py',
  '팀 전체에 열린 프로젝트 · ...': 'backend/restored_access.py',
  'admin 계정의 로그인 차단을 해제했습니다': 'backend/accounts_cli.py',
  '바뀐 판정을 이 검사에 반영하는 중입니다. 잠시 뒤 다시 시도하십시오.':
    'backend/api/v2/carried.py',
  '이 프로젝트의 검사 기록과 판정을 대조하지 못했습니다.': 'backend/api/v2/carried.py',
  '판정 기록이 사용 중이라 저장하지 못했습니다. 잠시 뒤 다시 시도하십시오.':
    'backend/api/v2/inspection.py',
  '업그레이드 시 이어받은 판정 재검 예정': 'backend/team_upgrade_precheck.py',
  '한 사람이 합격으로 판정했습니다. 두 사람 확인 대상이어서 다른 사람이 확인할 때까지 재검으로 둡니다.':
    'backend/api/v2/decision_reasons.py',
};

/** 파이썬 파일의 문자열. f-문자열의 {…}는 HOLE로 바꾼다. */
function pythonStrings(code: string): string[] {
  return [...code.matchAll(/(f?)"([^"\n]*)"|(f?)'([^'\n]*)'/g)].map((m) =>
    m[1] || m[3] ? (m[2] ?? m[4] ?? '').replace(/\{[^}]*\}/g, HOLE) : (m[2] ?? m[4] ?? ''),
  );
}

/** 역슬래시 뒤 글자. 줄바꿈(\\n)은 화면에서 두 줄로 보이고 설명서는 한 칸 띄어 인용하므로 빈칸으로 읽는다. */
const unescaped = (c: string): string => (c === 'n' ? ' ' : c);

/** 문자열 리터럴과 템플릿 리터럴을 꺼낸다. `${…}`는 '§' 한 글자로 바꾸고, 그 안의 리터럴도 따로 꺼낸다. 주석은 건너뛴다. */
export function literals(code: string): string[] {
  const out: string[] = [];
  let i = 0;
  const readTemplate = (): string => {
    // code[i] === '`'
    i++;
    let text = '';
    while (i < code.length && code[i] !== '`') {
      if (code[i] === '\\') {
        text += unescaped(code[i + 1] ?? '');
        i += 2;
      } else if (code[i] === '$' && code[i + 1] === '{') {
        i += 2;
        scan('}');
        i++;
        text += '§';
      } else text += code[i++];
    }
    i++;
    return text;
  };
  const readQuoted = (q: string): string => {
    i++;
    let text = '';
    while (i < code.length && code[i] !== q && code[i] !== '\n') {
      if (code[i] === '\\') {
        text += unescaped(code[i + 1] ?? '');
        i += 2;
      } else text += code[i++];
    }
    i++;
    return text;
  };
  /** 닫는 글자(stop)까지 읽는다. 중괄호 깊이를 센다. */
  function scan(stop: string | null) {
    let depth = 0;
    while (i < code.length) {
      const c = code[i]!;
      if (c === '/' && code[i + 1] === '/') {
        while (i < code.length && code[i] !== '\n') i++;
      } else if (c === '/' && code[i + 1] === '*') {
        const end = code.indexOf('*/', i + 2);
        i = end < 0 ? code.length : end + 2;
      } else if (c === '`') out.push(readTemplate());
      else if (c === "'" || c === '"') out.push(readQuoted(c));
      else if (c === '{') {
        depth++;
        i++;
      } else if (c === '}') {
        if (depth === 0 && stop === '}') return;
        depth--;
        i++;
      } else i++;
    }
  }
  scan(null);
  return out;
}

const HOLE = '§';
const SLOT = '¤';
const requiredMatches = (fixed: number) => Math.max(2, Math.ceil(fixed / 2));

/** 설명서 인용의 자리표시를 SLOT으로 바꾼다 */
export function slots(phrase: string): string {
  return phrase
    .replace(/<[^>]+>/g, SLOT)
    .replace(/…|\.\.\./g, SLOT)
    .replace(/○○/g, SLOT)
    .replace(/\d{1,2}:\d{2}/g, SLOT)
    .replace(/(?<![A-Za-z])[nNMKHP](?![A-Za-z])/g, SLOT)
    .replace(/\d[\d,.]*/g, SLOT);
}

/**
 * phrase(SLOT 포함)가 제품 문구 text(HOLE 포함)의 어떤 채움 안에 그대로 들어가는가.
 * HOLE은 설명서의 글자 1~24개(앞뒤 끝에서는 잘린 일부)에 맞고, SLOT은 제품 문구의 글자 1~40개(구멍 포함)에 맞는다.
 * 구멍이 설명서 대부분을 먹는 느슨한 맞춤을 막으려고, 글자 그대로 맞은 글자가 설명서의 절반 이상이어야 한다.
 */
export function within(phrase: string, text: string): boolean {
  const p = [...phrase];
  const t = [...text];
  const need = requiredMatches(p.filter((c) => c !== SLOT).length);
  const memo = new Map<number, number>();
  /** a부터 끝까지 맞출 때 글자 그대로 맞은 글자의 최대 수 (못 맞추면 -1) */
  const go = (a: number, b: number): number => {
    if (a === p.length) return 0;
    if (b === t.length) return -1;
    const key = a * (t.length + 1) + b;
    const hit = memo.get(key);
    if (hit !== undefined) return hit;
    let best = -1;
    const pc = p[a]!;
    const tc = t[b]!;
    if (tc === HOLE) {
      for (let k = 1; k <= 24 && a + k <= p.length; k++) {
        const rest = a + k === p.length ? 0 : go(a + k, b + 1);
        if (rest > best) best = rest;
      }
      if (pc === SLOT) best = Math.max(best, go(a + 1, b + 1));
    } else if (pc === SLOT) {
      // 자리표시는 설명서가 생략한 값이다: 구멍 하나, 숫자 한 묶음, 또는 글자 1~40개에 맞는다.
      if (a + 1 === p.length) best = 0;
      for (let e = b + 1; e <= t.length && e - b <= 40; e++) best = Math.max(best, go(a + 1, e));
    } else if (pc === tc) {
      const rest = go(a + 1, b + 1);
      if (rest >= 0) best = rest + 1;
    }
    memo.set(key, best);
    return best;
  };
  for (let b = 0; b < t.length; b++) {
    if (go(0, b) >= need) return true;
    // 설명서 첫머리가 구멍 끝부분에 걸친 경우
    if (t[b] === HOLE)
      for (let a = 1; a < p.length && a <= 24; a++) if (go(a, b + 1) >= need) return true;
  }
  return false;
}

/** 설명서 인용 하나 → 찾을 조각들 (화면 이동 경로는 나눠 찾는다) */
function pieces(quote: string): string[] {
  return quote
    .split(/\s+→\s+/)
    .map((s) => s.trim())
    .filter((s) => /[가-힣]/.test(s));
}

const manuals = new Map(
  readdirSync(MANUAL)
    .filter((f) => f.endsWith('.md') && !SKIP_DOCS.has(f))
    .map((doc) => [doc, readFileSync(join(MANUAL, doc), 'utf8')] as const),
);

function manualQuotes(): { doc: string; quote: string }[] {
  const found: { doc: string; quote: string }[] = [];
  for (const [doc, body] of manuals) {
    const text = body.replace(/```[\s\S]*?```/g, '');
    const marks = [/`([^`\n]+)`/g, ...(BOLD_NAMES.has(doc) ? [/\*\*([^*\n]+)\*\*/g] : [])];
    for (const mark of marks)
      for (const m of text.matchAll(mark)) {
        const quote = m[1]!;
        if (/[가-힣]/.test(quote)) found.push({ doc, quote });
      }
  }
  return found;
}

/** 화면 문구가 있는 파일: messages*.ts, 모델 이름표와 학습 화면의 단추 */
const corpus = [
  ...readdirSync(SRC)
    .filter((f) => /^messages.*\.ts$/.test(f) && !f.includes('.test.'))
    .map((f) => join(SRC, f)),
  join(SRC, 'domain', 'modelNames.ts'),
  join(SRC, 'screens', 'TrainScreen.tsx'),
  join(SRC, 'screens', 'train', 'UnseenComparison.tsx'),
]
  .flatMap((f) => literals(readFileSync(f, 'utf8')))
  .filter((s) => /[가-힣]/.test(s));

// 한 장에서 여러 문구를 조합할 수 있다. 각각 해당 문서에서 한 글자도 생략하지 않고 대조한다.
const composed = [
  ['labelling-guide.md', book.version(4)],
  ['inspector-details.md', copyResult.done('검사 보관 · 판정별 복사 폴더')],
  ['quick-start.md', firstGuide.title(firstGuide.roles.sample.name).split(' · ').at(-1)!],
  ['quality.md', `${result2.mistakes.kindFalse} 0`],
  ['reports.md', `${lifecycle.report.model} · ${lifecycle.report.again}`],
  ['reports.md', `${lifecycle.report.inspection} · ${lifecycle.report.again}`],
] as const;

// 같은 문구는 한 번만 찾는다. 글자 그대로의 부분 문자열과 자리표시 대조 모두
// 제품 문구에 들어 있는 두 글자 묶음으로 후보를 좁힌다.
function pairs(text: string): string[] {
  const chars = [...text];
  return chars.slice(1).map((c, i) => chars[i]! + c);
}

const labels = new Set(corpus);
const byPair = new Map<string, Set<string>>();
for (const label of labels) {
  for (const pair of pairs(label)) {
    if (!byPair.has(pair)) byPair.set(pair, new Set());
    byPair.get(pair)!.add(label);
  }
}

function matches(piece: string): boolean {
  if (labels.has(piece)) return true;
  const first = pairs(piece)[0];
  for (const label of first ? (byPair.get(first) ?? []) : labels)
    if (label.includes(piece)) return true;
  const want = slots(piece);
  const parts = want.split(SLOT);
  const fixed = [...parts.join('')];
  const need = requiredMatches(fixed.length);
  const checked = new Set<string>();
  for (const pair of parts.flatMap(pairs)) {
    for (const label of byPair.get(pair) ?? []) {
      if (checked.has(label)) continue;
      checked.add(label);
      // 구멍이 있어도 within이 요구하는 최소 글자 수는 그대로 맞아야 한다.
      if (label.includes(HOLE)) {
        if (fixed.filter((c) => label.includes(c)).length < need) continue;
      } else if (!parts.every((part) => label.includes(part))) continue;
      if (within(want, label)) return true;
    }
  }
  return false;
}

const matched = new Map<string, boolean>();
function onScreen(piece: string, doc: string): boolean {
  if (composed.some(([chapter, label]) => chapter === doc && label === piece)) return true;
  if (!matched.has(piece)) matched.set(piece, matches(piece));
  return matched.get(piece)!;
}

describe('설명서 인용 대조의 도구', () => {
  it('템플릿 리터럴의 자리와 안쪽 리터럴을 꺼내고 주석은 건너뛴다', () => {
    const code =
      "// 주석 '무시'\nconst a = { x: (n) => `내가 맡음 ${n > 1 ? `${n}건` : '한 건'} · ${t}부터` };";
    expect(literals(code)).toEqual(['§건', '한 건', '내가 맡음 § · §부터']);
  });
  it('자리표시와 구멍을 서로 맞춘다', () => {
    expect(within(slots('이전 저장 상태: 확인함'), '이전 저장 상태: §')).toBe(true);
    expect(within(slots('내가 맡음 · 14:02부터'), '§ · §부터')).toBe(true);
    expect(within(slots('사진 N장 중 M장 정답'), '§ 사진 §장 중 §장 정답')).toBe(true);
    expect(
      within(slots('판정은(는) 저장되지 않았습니다'), '시점(§)의 §은(는) 저장되지 않았습니다.'),
    ).toBe(true);
    expect(within(slots('양품으로 정하기'), '§으로 정하기')).toBe(true);
    expect(within(slots('없는 문구입니다'), '다른 §문구')).toBe(false);
  });
});

describe('설명서에 인용한 화면 문구', () => {
  const quotes = manualQuotes();
  it('그림과 첫 안내의 예시 수치와 역할은 실제 표기와 일치한다', () => {
    for (const [doc, quote] of composed) expect(quotes).toContainEqual({ doc, quote });
  });

  it('인용이 있다', () => {
    expect(quotes.length).toBeGreaterThan(100);
  });
  it('굵은 이름을 쓰는 쪽에서도 이름을 빠짐없이 대조하고, 회색 칸에는 키만 있다', () => {
    const count = (doc: string) => quotes.filter((q) => q.doc === doc).length;
    expect(count('inspector.md')).toBeGreaterThanOrEqual(25);
    expect(count('inspector-details.md')).toBeGreaterThanOrEqual(280);
    for (const doc of BOLD_NAMES) {
      const text = manuals.get(doc)!;
      const boxed = [...text.matchAll(/`([^`\n]+)`/g)].map((m) => m[1]!);
      expect(
        boxed.filter((q) => /[가-힣]/.test(q) && q !== '회색 칸'),
        doc,
      ).toEqual([]);
      // 두 줄에 걸친 굵은 글자나 짝이 없는 표시는 대조에서 빠진다
      expect(text.replace(/\*\*[^*\n]+\*\*/g, ''), doc).not.toContain('**');
    }
  });
  it('모두 제품 문구(messages*.ts)에 있다', () => {
    const missing = quotes
      .filter(({ quote }) => !(quote in NOT_SCREEN) && !(quote in FROM_SERVER))
      .flatMap(({ doc, quote }) =>
        pieces(quote)
          .filter((p) => !onScreen(p, doc))
          .map((p) => `${doc}: ${p}`),
      );
    expect([...new Set(missing)]).toEqual([]);
  });
  it('서버가 보이는 문구는 그 서버 파일에 있다', () => {
    const sources = new Map<string, string[]>();
    const missing = Object.entries(FROM_SERVER).filter(([quote, file]) => {
      if (!sources.has(file))
        sources.set(file, pythonStrings(readFileSync(join(REPO, file), 'utf8')));
      const strings = sources.get(file)!;
      const want = slots(quote);
      return !strings.some((s) => s.includes(quote) || within(want, s));
    });
    expect(missing).toEqual([]);
  });
  it('예외 목록에 설명서에서 쓰지 않는 항목이 없다', () => {
    const used = new Set(quotes.map((q) => q.quote));
    expect(
      [...Object.keys(NOT_SCREEN), ...Object.keys(FROM_SERVER)].filter((q) => !used.has(q)),
    ).toEqual([]);
  });
});
