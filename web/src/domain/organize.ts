import type {
  ClassificationDataset,
  DetectionDataset,
  Photo,
  SegmentationDataset,
} from '../api/types';
import type { BinCounts, PhotoFilter, PhotoMatch } from '../api/organize';
import { UNLABELED } from './dataset';
import { parseDay } from './format';
import { operationBound } from './operationTime';
import { siteZone } from './siteTime';

/**
 * 자료 정리 조건. 화면의 상태와 주소(?q=&tag=…)는 이 모양 하나로 오간다.
 * 비어 있는 칸은 조건이 아니다. 서버에는 cleanFilter의 결과만 보낸다.
 */
export type Missing = 'lot' | 'camera' | 'taken';
export type SnapshotScope = 'in' | 'added' | 'changed' | 'infoChanged';
/** 이름표 상태. 분류·양품 기준은 앞의 둘, 검출·분할은 뒤의 넷 (서버 photo_tags.label_state) */
export type LabelState = NonNullable<PhotoFilter['labelState']>;
export const LABEL_STATES: readonly LabelState[] = [
  'unlabeled',
  'labeled',
  'unreviewed',
  'reviewed',
  'marked',
  'empty',
];

export interface OrganizeFilter {
  q: string;
  tag: string;
  untagged: boolean;
  lot: string;
  camera: string;
  takenFrom: string;
  takenTo: string;
  missing: Missing | '';
  batch: string;
  snapshot: string;
  scope: SnapshotScope;
  labelState: LabelState | '';
  /** 가져온 날짜 (이 브라우저의 날짜, YYYY-MM-DD) */
  addedFrom: string;
  addedTo: string;
  /** 이름표를 확인한 사람, 두 번째 확인을 한 사람, 맡은 사람 (계정 이름) */
  reviewer: string;
  checker: string;
  assignee: string;
  unassigned: boolean;
  /** 모델 번호. 독립 시험 불량으로 세지 않은 그 모델의 시험 사진 (운영·결과 화면의 링크로 들어온다) */
  leftOut: string;
}

export const EMPTY_FILTER: OrganizeFilter = {
  q: '',
  tag: '',
  untagged: false,
  lot: '',
  camera: '',
  takenFrom: '',
  takenTo: '',
  missing: '',
  batch: '',
  snapshot: '',
  scope: 'in',
  labelState: '',
  addedFrom: '',
  addedTo: '',
  reviewer: '',
  checker: '',
  assignee: '',
  unassigned: false,
  leftOut: '',
};

const DATE = /^\d{4}-\d{2}-\d{2}$/;
export const validDay = (s: string) => DATE.test(s) && parseDay(s) !== null;

const ranges = {
  taken: ['takenFrom', 'takenTo'],
  added: ['addedFrom', 'addedTo'],
} as const;

export type DayField = (typeof ranges)[keyof typeof ranges][number];

/** 빈 날짜는 제한이 없다는 뜻이다. 쓰다 만 날짜와 순서가 뒤집힌 기간은 조회하지 않는다. */
export function dayIssue(filter: Pick<OrganizeFilter, DayField>) {
  for (const range of ['taken', 'added'] as const) {
    const [from, to] = ranges[range];
    for (const field of ranges[range]) {
      if (filter[field] && !validDay(filter[field])) return { range, fields: [field] };
    }
    if (filter[from] && filter[to] && filter[from] > filter[to])
      return { range, fields: [from, to] };
  }
  return null;
}

/** 현장 날짜 하루의 시작(초). 다음 날의 시작을 구하려면 days=1. 날짜 고르개가 보이는 날과 같은 날이다. */
export function localDayStart(date: string, days: 0 | 1 = 0): number {
  const bound = operationBound(date, days === 1, siteZone());
  // 서버가 받는 등록 시각의 범위 밖은 경계에 맞춘다. 현장 자정이 기준 시각보다 이를 수 있다.
  const seconds = bound ? Date.parse(bound) / 1000 : Infinity;
  return Math.max(0, Math.min(1e11, seconds));
}

/** 조건이 하나라도 있는가 (비교 방식만 바뀐 것은 조건이 아니다) */
export function isActive(f: OrganizeFilter): boolean {
  return Boolean(
    f.q.trim() ||
    f.tag ||
    f.untagged ||
    f.lot ||
    f.camera ||
    validDay(f.takenFrom) ||
    validDay(f.takenTo) ||
    f.missing ||
    f.batch ||
    f.snapshot ||
    f.labelState ||
    validDay(f.addedFrom) ||
    validDay(f.addedTo) ||
    f.reviewer ||
    f.checker ||
    f.assignee ||
    f.unassigned ||
    f.leftOut,
  );
}

/** 서버에 보낼 조건 (빈 칸과 잘못된 날짜는 뺀다) */
export function cleanFilter(f: OrganizeFilter): PhotoFilter {
  const out: PhotoFilter = {};
  if (f.q.trim()) out.q = f.q.trim();
  if (f.tag) out.tags = [f.tag];
  if (f.untagged) out.untagged = true;
  if (f.lot) out.lot = f.lot;
  if (f.camera) out.camera = f.camera;
  if (validDay(f.takenFrom)) out.takenFrom = f.takenFrom;
  if (validDay(f.takenTo)) out.takenTo = f.takenTo;
  if (f.missing) out.missing = f.missing;
  if (f.batch) out.batch = f.batch;
  if (f.snapshot) {
    out.snapshot = f.snapshot;
    out.snapshotScope = f.scope;
  }
  if (f.labelState) out.labelState = f.labelState;
  // 가져온 날짜는 현장 시간대의 하루로 센다: 시작일 0시부터 끝일 다음 날 0시 전까지
  if (validDay(f.addedFrom)) out.addedFrom = localDayStart(f.addedFrom);
  if (validDay(f.addedTo)) out.addedTo = localDayStart(f.addedTo, 1);
  if (f.reviewer) out.reviewer = f.reviewer;
  if (f.checker) out.checker = f.checker;
  if (f.assignee) out.assignee = f.assignee;
  if (f.unassigned) out.unassigned = true;
  if (f.leftOut) out.leftOut = f.leftOut;
  return out;
}

/** 주소의 조건 이름. 다른 화면 상태(show 등)와 겹치지 않는다. */
const PARAMS: Record<Exclude<keyof OrganizeFilter, 'untagged' | 'unassigned'>, string> = {
  q: 'q',
  tag: 'tag',
  lot: 'lot',
  camera: 'camera',
  takenFrom: 'from',
  takenTo: 'to',
  missing: 'missing',
  batch: 'batch',
  snapshot: 'snap',
  scope: 'scope',
  labelState: 'state',
  addedFrom: 'added-from',
  addedTo: 'added-to',
  reviewer: 'by',
  checker: 'checker',
  assignee: 'assignee',
  leftOut: 'left-out',
};
const ALL_PARAMS = [...Object.values(PARAMS), 'untagged', 'unassigned'];

export function filterFromParams(
  params: URLSearchParams,
  options?: { keepDayInputs: boolean },
): OrganizeFilter {
  const get = (k: string) => (params.get(k) ?? '').slice(0, 100);
  // 공유한 주소에 틀린 날짜가 있으면 화면에서 바로잡을 수 있게 원문을 남긴다.
  const day = (k: string) => (options?.keepDayInputs || validDay(get(k)) ? get(k) : '');
  const missing = get(PARAMS.missing);
  const scope = get(PARAMS.scope);
  return {
    q: get(PARAMS.q),
    tag: get(PARAMS.tag),
    untagged: params.get('untagged') === '1',
    lot: get(PARAMS.lot),
    camera: get(PARAMS.camera),
    takenFrom: day(PARAMS.takenFrom),
    takenTo: day(PARAMS.takenTo),
    missing: missing === 'lot' || missing === 'camera' || missing === 'taken' ? missing : '',
    batch: get(PARAMS.batch),
    snapshot: get(PARAMS.snapshot),
    scope: scope === 'added' || scope === 'changed' || scope === 'infoChanged' ? scope : 'in',
    labelState: (LABEL_STATES as readonly string[]).includes(get(PARAMS.labelState))
      ? (get(PARAMS.labelState) as LabelState)
      : '',
    addedFrom: day(PARAMS.addedFrom),
    addedTo: day(PARAMS.addedTo),
    reviewer: get(PARAMS.reviewer),
    checker: get(PARAMS.checker),
    assignee: params.get('unassigned') === '1' ? '' : get(PARAMS.assignee),
    unassigned: params.get('unassigned') === '1',
    leftOut: get(PARAMS.leftOut),
  };
}

/** 조건을 주소에 쓴다. 다른 매개변수는 그대로 둔다. */
export function writeParams(prev: URLSearchParams, f: OrganizeFilter): URLSearchParams {
  const next = new URLSearchParams(prev);
  for (const k of ALL_PARAMS) next.delete(k);
  for (const [key, param] of Object.entries(PARAMS) as [keyof typeof PARAMS, string][]) {
    const value = f[key];
    if (key === 'scope' && (!f.snapshot || value === 'in')) continue;
    if (value) next.set(param, value);
  }
  if (f.untagged) next.set('untagged', '1');
  if (f.unassigned) next.set('unassigned', '1');
  return next;
}

/** 같은 조건이면 같은 열쇠 (질의 캐시) */
export function filterKey(f: OrganizeFilter): string {
  return JSON.stringify(cleanFilter(f));
}

/** 서버가 준 이름표(이름 또는 역할, 가짜 어댑터는 id) → 칸 id. 없음은 null 또는 '' */
export function binOf(ds: ClassificationDataset, label: string | null): string {
  if (label === null || label === '') return UNLABELED;
  return (
    ds.labels.find((l) => l.id === label)?.id ??
    ds.labels.find((l) => l.name === label)?.id ??
    UNLABELED
  );
}

/**
 * 칸 방식의 데이터에서 조건에 맞는 사진만 남긴다. 칸마다의 수는 맞는 사진 수이고, 맞는 사진은 모두 받아 둔
 * 상태다 (더 보기가 서버에서 조건 없는 사진을 받아 오지 않는다). 이름표 목록과 양품 기준 준비 상태는 그대로 둔다.
 */
export function filterClassification(
  ds: ClassificationDataset,
  match: PhotoMatch,
): ClassificationDataset {
  const photos: Record<string, Photo> = {};
  const byBin = new Map<string, string[]>();
  for (const id of match.ids) {
    const photo = ds.photos[id] ?? match.photos[id];
    if (!photo) continue;
    photos[id] = photo;
    const bin = binOf(ds, match.labelOf[id] ?? null);
    const list = byBin.get(bin) ?? [];
    list.push(id);
    byBin.set(bin, list);
  }
  const unlabeled = byBin.get(UNLABELED) ?? [];
  return {
    ...ds,
    photos,
    labels: ds.labels.map((l) => {
      const ids = byBin.get(l.id) ?? [];
      return { ...l, photoIds: ids, count: ids.length };
    }),
    unlabeled,
    unlabeledCount: unlabeled.length,
    duplicateCount: Object.values(photos).filter((p) => p.duplicateOf).length,
  };
}

/**
 * 칸 방식의 조건 결과(서버가 센 칸별 수, 칸마다 앞에서부터 받은 사진)로 보드에 줄 데이터를 만든다.
 * 칸의 수는 맞는 사진 전체이고 사진은 받은 만큼이다 (더 보기·크게 보기가 칸마다 더 받는다).
 */
export function binsDataset(
  ds: ClassificationDataset,
  counts: BinCounts,
  pages: Record<string, readonly Photo[] | undefined>,
): ClassificationDataset {
  const totals = new Map<string, number>();
  for (const [label, n] of Object.entries(counts.bins)) {
    const bin = binOf(ds, label);
    totals.set(bin, (totals.get(bin) ?? 0) + n);
  }
  const photos: Record<string, Photo> = {};
  const idsOf = (bin: string) => {
    const list = totals.get(bin) ? (pages[bin] ?? []) : [];
    for (const p of list) {
      // 저장할 판은 사진을 보여 준 칸에서 읽은 값이어야 한다.
      const original = ds.photos[p.id];
      photos[p.id] =
        original && (p.revision === undefined || p.revision === original.revision) ? original : p;
    }
    return list.map((p) => p.id);
  };
  const labels = ds.labels.map((l) => ({
    ...l,
    photoIds: idsOf(l.id),
    count: totals.get(l.id) ?? 0,
  }));
  const unlabeled = idsOf(UNLABELED);
  return {
    ...ds,
    photos,
    labels,
    unlabeled,
    unlabeledCount: totals.get(UNLABELED) ?? 0,
    duplicateCount: Object.values(photos).filter((p) => p.duplicateOf).length,
  };
}

/**
 * 검출·분할 편집기의 사진 목록에서 조건에 맞는 사진만 남긴다. 편집기의 앞뒤 이동·번호로 가기·미확인만이 모두
 * 이 목록 안에서 움직인다. 배경에서 받는 중이라는 표시(more)는 정리 막대가 대신 알린다.
 */
export function filterPhotoList<T extends DetectionDataset | SegmentationDataset>(
  ds: T,
  match: PhotoMatch,
): T {
  const wanted = new Set(match.ids);
  const out = { ...ds, photos: ds.photos.filter((p) => wanted.has(p.id)) };
  delete out.more;
  return out;
}

/** 받아 둔 사진 가운데 조건에 맞는 수 (검출·분할은 배경에서 받는 동안 matched보다 적다) */
export function loadedMatches(ds: DetectionDataset | SegmentationDataset, match: PhotoMatch) {
  const wanted = new Set(match.ids);
  return ds.photos.reduce((count, p) => count + (wanted.has(p.id) ? 1 : 0), 0);
}

/** 태그 입력 검사 (서버와 같은 규칙). 맞으면 정리한 태그, 아니면 null */
export function cleanTag(raw: string): string | null {
  const tag = raw.split(/\s+/).filter(Boolean).join(' ');
  if (!tag || tag.length > 40 || /[,;|\p{Cc}]/u.test(tag)) return null;
  return tag;
}

/** 서버의 촬영 일시('2026-03-04T09:15:00') → '2026-03-04 09:15' */
export function formatTaken(value: string | null | undefined): string | null {
  if (!value) return null;
  const m = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})/.exec(value);
  return m ? `${m[1]} ${m[2]}` : value;
}

/** datetime-local 입력('2026-03-04T09:15') → 서버가 받는 형식 */
export function takenInput(value: string): string | null {
  const m = /^(\d{4}-\d{2}-\d{2})(?:T(\d{2}:\d{2})(?::\d{2})?)?$/.exec(value.trim());
  if (!m) return null;
  return m[2] ? `${m[1]} ${m[2]}` : (m[1] as string);
}
