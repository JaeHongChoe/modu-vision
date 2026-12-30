import { hashKey } from '@tanstack/react-query';
import type { ReadingBox, Reading, TextRule } from '../api/reading';
import { sfResult } from '../messages.sfResult';

export function readerResultPath(projectId: string, modelId: string, photoId?: string) {
  const params = new URLSearchParams({ reader: modelId });
  if (photoId) params.set('photo', photoId);
  return `/p/${encodeURIComponent(projectId)}/result?${params}`;
}

/** 문자 읽기의 순수 계산: 상자 편집, 규칙, 신뢰도, 초안 보관. */

export interface RegionDraft {
  id: string;
  /** 참조 사진 픽셀 좌표. 자동 검출 리더에서는 null */
  box: ReadingBox | null;
  rule: TextRule;
}

export const MIN_SIDE = 4;

export type Handle = 'nw' | 'ne' | 'sw' | 'se';

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/** 끌기로 그린 두 점을 사진 안의 상자로 (거꾸로 끌어도 같다). 너무 작으면 null */
export function boxFromDrag(
  a: [number, number],
  b: [number, number],
  width: number,
  height: number,
): ReadingBox | null {
  const x0 = clamp(Math.round(Math.min(a[0], b[0])), 0, width);
  const x1 = clamp(Math.round(Math.max(a[0], b[0])), 0, width);
  const y0 = clamp(Math.round(Math.min(a[1], b[1])), 0, height);
  const y1 = clamp(Math.round(Math.max(a[1], b[1])), 0, height);
  return x1 - x0 < MIN_SIDE || y1 - y0 < MIN_SIDE ? null : [x0, y0, x1, y1];
}

/** 상자를 (dx, dy)만큼 옮긴다. 사진 밖으로 나가지 않는다. */
export function moveBox(
  box: ReadingBox,
  dx: number,
  dy: number,
  width: number,
  height: number,
): ReadingBox {
  const w = box[2] - box[0];
  const h = box[3] - box[1];
  const x = clamp(box[0] + dx, 0, width - w);
  const y = clamp(box[1] + dy, 0, height - h);
  return [x, y, x + w, y + h];
}

/** 모서리를 끌어 크기를 바꾼다. 반대쪽 모서리는 그대로이고 최소 크기를 지킨다. */
export function resizeBox(
  box: ReadingBox,
  handle: Handle,
  to: [number, number],
  width: number,
  height: number,
): ReadingBox {
  let [l, t, r, b] = box;
  const x = clamp(Math.round(to[0]), 0, width);
  const y = clamp(Math.round(to[1]), 0, height);
  if (handle === 'nw' || handle === 'sw') l = Math.min(x, r - MIN_SIDE);
  else r = Math.max(x, l + MIN_SIDE);
  if (handle === 'nw' || handle === 'ne') t = Math.min(y, b - MIN_SIDE);
  else b = Math.max(y, t + MIN_SIDE);
  return [l, t, r, b];
}

/** 오른쪽·아래 경계를 키보드로 늘이거나 줄인다. */
export function growBox(
  box: ReadingBox,
  dw: number,
  dh: number,
  width: number,
  height: number,
): ReadingBox {
  return [
    box[0],
    box[1],
    clamp(box[2] + dw, box[0] + MIN_SIDE, width),
    clamp(box[3] + dh, box[1] + MIN_SIDE, height),
  ];
}

export const boxInside = (box: ReadingBox, width: number, height: number): boolean =>
  0 <= box[0] &&
  box[0] < box[2] &&
  box[2] <= width &&
  0 <= box[1] &&
  box[1] < box[3] &&
  box[3] <= height;

/** 위쪽 → 왼쪽 순서. 자동 검출 리더는 이 순서로 규칙을 영역에 대응시킨다. */
export function sortReadingOrder<T extends { box: ReadingBox | null }>(items: readonly T[]): T[] {
  return [...items].sort((a, b) => {
    const [ax, ay] = a.box ?? [0, 0];
    const [bx, by] = b.box ?? [0, 0];
    return ay - by || ax - bx;
  });
}

// ----- 규칙 -----

/** 규칙에 값이 하나라도 있는가 (없으면 자유 전사) */
export const hasRule = (rule: TextRule): boolean =>
  Boolean(rule.expected || rule.allowed || rule.pattern || rule.checksum) || (rule.length ?? 0) > 0;

/** 빈 칸은 보내지 않는다 (서버는 빈 문자열을 거절한다). */
export function cleanRule(rule: TextRule): TextRule {
  const out: TextRule = {};
  if (rule.expected) out.expected = rule.expected;
  if (rule.allowed) out.allowed = rule.allowed;
  if (rule.length && rule.length > 0) out.length = rule.length;
  if (rule.pattern) out.pattern = rule.pattern;
  if (rule.checksum) out.checksum = rule.checksum;
  return out;
}

/** 서버 규칙: @는 영문 대문자 한 자, #은 숫자 한 자, 나머지는 그대로. 예 KA-###### → KA-387614 */
export function matchesPattern(pattern: string, text: string): boolean {
  if (pattern.length !== text.length) return false;
  return [...pattern].every((p, i) => {
    const c = text[i] as string;
    return p === '@' ? /^[A-Z]$/.test(c) : p === '#' ? /^[0-9]$/.test(c) : p === c;
  });
}

export function luhn(text: string): boolean {
  if (!/^\d+$/.test(text)) return false;
  let sum = 0;
  [...text].reverse().forEach((c, i) => {
    let d = Number(c) * (1 + (i % 2));
    if (d > 9) d -= 9;
    sum += d;
  });
  return sum % 10 === 0;
}

/** 이 글자들이 규칙을 지키는가. 규칙이 없으면 null (판단할 근거 없음) */
export function satisfies(text: string, rule: TextRule): boolean | null {
  if (!hasRule(rule)) return null;
  if (rule.expected && text !== rule.expected) return false;
  if (rule.length && text.length !== rule.length) return false;
  if (rule.allowed && ![...text].every((c) => (rule.allowed as string).includes(c))) return false;
  if (rule.pattern && !matchesPattern(rule.pattern, text)) return false;
  if (rule.checksum === 'luhn' && !luhn(text)) return false;
  return true;
}

/** 규칙 종류별 점수 하한 (docs/rebuild/ocr.md "신뢰도와 판정") */
export function scoreFloor(rule: TextRule): number {
  if (rule.expected || rule.checksum) return 0.5;
  if (rule.pattern) return 0.65;
  return hasRule(rule) ? 0.95 : 0.98;
}

// ----- 결과 -----

/** 문자별 점수 중 가장 낮은 문자의 위치. 점수가 없으면 -1 */
export function weakestIndex(scores: readonly number[]): number {
  let at = -1;
  scores.forEach((s, i) => {
    if (at < 0 || s < (scores[at] as number)) at = i;
  });
  return at;
}

export type ConfidenceLevel = 'high' | 'mid' | 'low';

/** 기준(영역의 임계값)을 넘으면 high, 기준이 없거나 못 넘으면 낮은 쪽 */
export function confidenceLevel(score: number, threshold: number | null): ConfidenceLevel {
  if (threshold !== null && score > threshold) return 'high';
  return score >= 0.5 ? 'mid' : 'low';
}

/** 확신도의 백분율. 정답 수를 센 비율이 아니므로 반올림한 값을 그대로 쓴다 */
export const confidenceText = (v: number): string => `${(v * 100).toFixed(1)}%`;

/** 읽기 정확도의 백분율. 보고서(report_cover.percent)와 같이, 틀린 것이 남아 있으면 100.0%로 쓰지 않는다 */
export function percent(v: number): string {
  const text = confidenceText(v);
  if (v > 0 && text === '0.0%') return sfResult.rate.belowPointOne;
  if (v < 1 && text === '100.0%') return sfResult.rate.overNinetyNine;
  return text;
}

/** 한 사진의 읽은 글자를 영역 순서대로 이은 한 줄 */
export const readingLine = (readings: readonly Reading[]): string =>
  readings.map((r) => r.text || '∅').join(' · ');

// ----- 초안 (리더를 만들기 전의 영역·정답) -----

export interface CalibrationDraft {
  photoId: string;
  texts: string[];
}

export interface ReadingDraft {
  referencePhotoId: string | null;
  regions: RegionDraft[];
  calibration: CalibrationDraft[];
  answerRegionIds?: string[] | null;
  checkAnswers?: boolean;
  detector: 'mobile' | 'server';
  recognizer: 'mobile' | 'server';
  enhanced: boolean;
  automatic: boolean;
}

/** 정답 열의 기준은 영역 번호가 아니라 고유 ID다. 이전 초안의 짝 없는 값도 확인 전까지 보관한다. */
export function answersFor(draft: ReadingDraft, regions: RegionDraft[]) {
  const old = draft.answerRegionIds ?? sortReadingOrder(draft.regions).map((r) => r.id);
  const ids = regions.map((r) => r.id);
  const indices = ids.map((id) => old.indexOf(id));
  return {
    regions,
    answerRegionIds: ids,
    checkAnswers: draft.calibration.length > 0 && (draft.checkAnswers || !draft.answerRegionIds),
    calibration: draft.calibration.map(({ photoId, texts }) => ({
      photoId,
      texts: [...indices.map((i) => texts[i] ?? ''), ...texts.slice(old.length)],
    })),
  };
}

export const emptyDraft = (): ReadingDraft => ({
  referencePhotoId: null,
  regions: [],
  calibration: [],
  detector: 'mobile',
  recognizer: 'mobile',
  enhanced: true,
  automatic: false,
});

export type DraftPart = 'reference' | 'regions' | 'rules' | 'answers' | 'settings';

/** 두 초안에서 서로 다른 부분. 비어 있으면 같은 초안이다. 설정처럼 그림에서 보이지 않는 차이도 이름으로 알린다. */
export function draftDifferences(a: ReadingDraft, b: ReadingDraft): DraftPart[] {
  const shared = new Set(
    b.regions.map((r) => r.id).filter((id) => a.regions.some((r) => r.id === id)),
  );
  const parts = (d: ReadingDraft): Record<DraftPart, unknown> => ({
    reference: d.referencePhotoId ?? null,
    regions: d.regions.map((r) => [r.id, r.box ?? null]),
    // 한쪽에만 있는 영역은 이미 영역의 차이다
    rules: Object.fromEntries(
      d.regions.filter((r) => shared.has(r.id)).map((r) => [r.id, cleanRule(r.rule)]),
    ),
    answers: [
      d.calibration.filter((c) => c.texts.length > 0),
      d.answerRegionIds ?? null,
      d.checkAnswers ?? false,
    ],
    settings: [d.detector, d.recognizer, d.enhanced, d.automatic],
  });
  const [one, two] = [parts(a), parts(b)];
  return (Object.keys(one) as DraftPart[]).filter((k) => hashKey([one[k]]) !== hashKey([two[k]]));
}

// 팀에서는 계정마다 따로 둔다. 로그인 없이 쓰는 설치의 이름에는 계정이 없다.
const named = (name: string, projectId: string, owner?: string) =>
  owner === undefined
    ? `${name}:${projectId}`
    : `${name}:team/${encodeURIComponent(owner)}/${projectId}`;

export type Store = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>;

const asDraft = (v: Partial<ReadingDraft>): ReadingDraft => ({
  ...emptyDraft(),
  ...v,
  regions: Array.isArray(v.regions) ? v.regions : [],
  calibration: Array.isArray(v.calibration) ? v.calibration : [],
});

/**
 * 이 창이 보내지 않은 내용 (sessionStorage). 다시 불러오거나 복제한 창, 되살린 창이 찾는다.
 * 찾은 것은 사람에게 묻기 전에 보내지 않으므로, 누가 언제 남겼는지는 적지 않는다.
 */
export interface UnsentDraft {
  draft: ReadingDraft;
}

const unsentKey = (projectId: string, owner?: string) =>
  named('mv-reading-unsent', projectId, owner);

export function readUnsent(
  projectId: string,
  storage: Store | null,
  owner?: string,
): UnsentDraft | null {
  try {
    const v = JSON.parse(
      storage?.getItem(unsentKey(projectId, owner)) ?? 'null',
    ) as UnsentDraft | null;
    return v?.draft ? { draft: asDraft(v.draft) } : null;
  } catch {
    return null;
  }
}

/** 이 계정이 이 창에 보내지 않은 내용을 남긴 프로젝트 */
export function unsentProjects(
  storage: Pick<Storage, 'length' | 'key'> | null,
  owner?: string,
): string[] {
  const start = unsentKey('', owner);
  try {
    return Array.from({ length: storage?.length ?? 0 }, (_, i) => storage!.key(i) ?? '')
      .filter((key) => key.startsWith(start) && (owner !== undefined || !key.includes(':team/')))
      .map((key) => key.slice(start.length));
  } catch {
    return [];
  }
}

/**
 * 이 창의 저장소에 남겼으면 true. null이면 지운다.
 * 남기지 못하면 앞서 남긴 것도 지운다. 두면 다시 불러온 뒤에 사람이 이미 되돌린 옛 변경을 권한다.
 */
export function writeUnsent(
  projectId: string,
  value: UnsentDraft | null,
  storage: Store | null,
  owner?: string,
): boolean {
  try {
    if (value) storage?.setItem(unsentKey(projectId, owner), JSON.stringify(value));
    else storage?.removeItem(unsentKey(projectId, owner));
    return storage !== null;
  } catch {
    if (value) writeUnsent(projectId, null, storage, owner);
    return false;
  }
}

/** 이전 버전이 localStorage에 남긴 사본. 이 버전은 읽고 지우기만 하고 쓰지 않는다. */
export interface OldCopy {
  raw: string;
  draft: ReadingDraft;
  /** 서버가 받은 내용이라고 적혀 있다. 보내지 않은 것이 없다 */
  confirmed: boolean;
  /** 다른 창이 남긴, 보내지 못한 초안들 */
  others: ReadingDraft[];
}

const oldKey = (projectId: string, owner?: string) => named('mv-reading-draft', projectId, owner);

/** 팀에서는 계정이 적힌 사본만 읽는다. 작성자를 모르는 사본은 누구에게도 보이지 않고 지우지도 않는다. */
export function readOldCopy(
  projectId: string,
  storage: Store | null,
  owner?: string,
): OldCopy | null {
  try {
    const raw = storage?.getItem(oldKey(projectId, owner));
    if (!raw) return null;
    const v = JSON.parse(raw) as Partial<ReadingDraft> & {
      unsent?: unknown;
      base?: unknown;
      others?: ({ draft?: Partial<ReadingDraft> } | null)[];
    };
    const confirmed = !v.unsent && typeof v.base === 'string';
    const others = (Array.isArray(v.others) ? v.others : []).flatMap((o) =>
      o?.draft ? [asDraft(o.draft)] : [],
    );
    for (const key of ['unsent', 'base', 'others'] as const)
      delete (v as Record<string, unknown>)[key];
    return { raw, draft: asDraft(v), confirmed, others };
  } catch {
    return null;
  }
}

/** 읽은 뒤에 이전 버전의 창이 새로 쓴 사본은 지우지 않는다. */
export function removeOldCopy(
  projectId: string,
  raw: string,
  storage: Store | null,
  owner?: string,
) {
  try {
    if (storage?.getItem(oldKey(projectId, owner)) === raw)
      storage.removeItem(oldKey(projectId, owner));
  } catch {
    /* 저장소를 쓸 수 없는 브라우저 */
  }
}

const answeredKey = (projectId: string, owner?: string) =>
  named('mv-reading-answered', projectId, owner);

/** 이전 버전의 사본에 든 초안 가운데 이 창에서 이미 답한 것 (sessionStorage). 사본을 지울 때 함께 지운다. */
export function readAnswered(
  projectId: string,
  storage: Store | null,
  owner?: string,
): ReadingDraft[] {
  try {
    const v: unknown = JSON.parse(storage?.getItem(answeredKey(projectId, owner)) ?? '[]');
    return Array.isArray(v) ? v.map((d) => asDraft((d ?? {}) as Partial<ReadingDraft>)) : [];
  } catch {
    return [];
  }
}

export function writeAnswered(
  projectId: string,
  drafts: ReadingDraft[] | null,
  storage: Store | null,
  owner?: string,
) {
  try {
    if (drafts?.length) storage?.setItem(answeredKey(projectId, owner), JSON.stringify(drafts));
    else storage?.removeItem(answeredKey(projectId, owner));
  } catch {
    /* 남기지 못하면 다시 불러온 뒤에 한 번 더 묻는다 */
  }
}

/** 저장소를 막은 브라우저에서는 이름을 읽는 것만으로 예외가 난다. */
export function browserStorage(kind: 'localStorage' | 'sessionStorage'): Storage | null {
  try {
    return globalThis[kind] ?? null;
  } catch {
    return null;
  }
}

export type DraftProblem =
  'no_reference' | 'no_regions' | 'box_outside' | 'no_calibration' | 'calibration_incomplete';

/** 리더를 만들기 전 점검. 서버가 거절할 이유를 먼저 알려 준다. */
export function draftProblems(
  draft: ReadingDraft,
  size: { width: number; height: number } | null,
  ready: { transcriptModelId: string | null },
): DraftProblem[] {
  const out: DraftProblem[] = [];
  if (!draft.referencePhotoId) out.push('no_reference');
  if (draft.regions.length === 0) out.push('no_regions');
  if (
    size &&
    !draft.automatic &&
    draft.regions.some((r) => !r.box || !boxInside(r.box, size.width, size.height))
  )
    out.push('box_outside');
  if (!ready.transcriptModelId) {
    if (draft.calibration.length === 0) out.push('no_calibration');
    else if (
      draft.calibration.some(
        (c) => c.texts.length !== draft.regions.length || c.texts.some((t) => !t),
      )
    )
      out.push('calibration_incomplete');
  }
  return out;
}
