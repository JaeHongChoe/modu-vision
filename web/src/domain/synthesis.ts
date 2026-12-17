import type { Synthesis } from '../api/generated';

/**
 * 결함 생성(양품 합성)의 설정. 서버 계약: docs/rebuild/synthetic-defects.md, backend/api/v2/synthesis_options.py.
 * 카탈로그의 `synthesis`가 생성 방법과 범위(JSON Schema)를 준다. 화면은 그 스키마에서 종류와 기본값을 읽는다.
 */
export type SynthesisSettings = Synthesis;
export type SynthesisMode = NonNullable<Synthesis['mode']>;
export type DefectKind = NonNullable<Synthesis['kinds']>[number];

/** 마스크에 색을 입히면서 실제 달라진 픽셀의 수와 양 끝을 한 번만 읽는다. */
export function tintChanges(data: Uint8ClampedArray, width: number) {
  let count = 0;
  let left = width;
  let top = Infinity;
  let right = -1;
  let bottom = -1;
  for (let i = 0; i < data.length; i += 4) {
    if ((data[i] ?? 0) <= 127) {
      data[i + 3] = 0;
      continue;
    }
    const x = (i / 4) % width;
    const y = Math.floor(i / 4 / width);
    left = Math.min(x, left);
    right = Math.max(x, right);
    top = Math.min(y, top);
    bottom = y;
    count++;
    data[i] = 229;
    data[i + 1] = 72;
    data[i + 2] = 77;
    data[i + 3] = 190;
  }
  return {
    count,
    bounds: count ? { x: left, y: top, width: right - left + 1, height: bottom - top + 1 } : null,
  };
}

/** 서버가 알려 주는 순서와 같다 */
export const DEFECT_KINDS: readonly DefectKind[] = [
  'scratch',
  'crack',
  'spot',
  'stain',
  'chip',
  'dent',
  'discolouration',
  'particle',
];

/** 서버가 학습 결과에 기록하는 사진·결함 수. 관심 영역이 없는 실제 불량은 영역 수를 세지 못한다. */
export interface SynthesisCounts {
  /** 학습에 쓴 양품 원본 수 */
  goodPhotos?: number;
  /** 학습에 직접 쓴 실제 불량 원본 수 (합성 전용 모드에서는 0) */
  realDefectPhotos?: number;
  realDefectRegions?: number;
  realDefectPhotosWithoutRegions?: number;
  /** 생성한 결함 수 */
  syntheticDefects?: number;
  /** 생성한 결함 중 실제 결함을 붙여넣은 수 */
  pastedDefects?: number;
}

interface PropertySchema {
  default?: unknown;
  items?: { enum?: unknown[] };
  exclusiveMinimum?: number;
  minimum?: number;
  maximum?: number;
}

export interface SynthesisSpec {
  kinds: DefectKind[];
  defaults: Required<
    Pick<
      Synthesis,
      | 'kinds'
      | 'size'
      | 'contrast'
      | 'blur'
      | 'orientation'
      | 'roiFraction'
      | 'syntheticPerGood'
      | 'realFraction'
      | 'pasteFraction'
    >
  >;
  /** 사진당(양품 타일당) 생성 수의 범위: 0 초과, 이 값 이하 */
  perGoodMax: number;
}

const FALLBACK: SynthesisSpec['defaults'] = {
  kinds: [...DEFECT_KINDS],
  size: [8, 48],
  contrast: [0.15, 0.8],
  blur: [0, 2],
  orientation: [0, 180],
  roiFraction: [0, 0, 1, 1],
  syntheticPerGood: 1,
  realFraction: 1,
  pasteFraction: 0,
};

const isNumbers = (v: unknown, n: number): v is number[] =>
  Array.isArray(v) && v.length === n && v.every((x) => typeof x === 'number');

/** 카탈로그의 synthesis 스키마에서 종류·기본값·상한을 읽는다. 모르는 값은 서버 문서의 기본값으로 대신한다. */
export function synthesisSpec(schema: unknown): SynthesisSpec {
  const props =
    schema && typeof schema === 'object'
      ? ((schema as { properties?: Record<string, PropertySchema> }).properties ?? {})
      : {};
  const kinds = (props.kinds?.items?.enum ?? []).filter((k): k is DefectKind =>
    (DEFECT_KINDS as readonly unknown[]).includes(k),
  );
  const pick = <K extends 'size' | 'contrast' | 'blur' | 'orientation'>(key: K, n = 2) => {
    const d = props[key]?.default;
    return isNumbers(d, n) ? d : FALLBACK[key];
  };
  const num = (key: 'syntheticPerGood' | 'realFraction' | 'pasteFraction') => {
    const d = props[key]?.default;
    return typeof d === 'number' ? d : FALLBACK[key];
  };
  const roi = props.roiFraction?.default;
  const defaults: SynthesisSpec['defaults'] = {
    kinds: kinds.length ? kinds : FALLBACK.kinds,
    size: pick('size'),
    contrast: pick('contrast'),
    blur: pick('blur'),
    orientation: pick('orientation'),
    roiFraction: isNumbers(roi, 4) ? roi : FALLBACK.roiFraction,
    syntheticPerGood: num('syntheticPerGood'),
    realFraction: num('realFraction'),
    pasteFraction: num('pasteFraction'),
  };
  return {
    kinds: defaults.kinds,
    defaults,
    perGoodMax: props.syntheticPerGood?.maximum ?? 4,
  };
}

/** 서버 검증과 같은 범위 검사. 틀리면 이유(필드 이름)를 돌려준다. */
export function synthesisProblem(
  s: Required<
    Pick<
      Synthesis,
      'kinds' | 'size' | 'contrast' | 'blur' | 'orientation' | 'roiFraction' | 'syntheticPerGood'
    >
  > &
    Synthesis,
  perGoodMax = 4,
): string | null {
  const pair = (p: number[], lo: number, hi: number) =>
    lo <= p[0]! && p[0]! <= p[1]! && p[1]! <= hi;
  if (s.kinds.length === 0) return 'kinds';
  if (!pair(s.size, 3, 1024) || !s.size.every(Number.isInteger)) return 'size';
  if (!pair(s.contrast, 0.01, 1)) return 'contrast';
  if (!pair(s.blur, 0, 16)) return 'blur';
  if (!pair(s.orientation, -360, 360)) return 'orientation';
  const [l, t, r, b] = s.roiFraction as [number, number, number, number];
  if (!(0 <= l && l < r && r <= 1 && 0 <= t && t < b && b <= 1)) return 'roiFraction';
  if (!(s.syntheticPerGood > 0 && s.syntheticPerGood <= perGoodMax)) return 'syntheticPerGood';
  if (s.realFraction !== undefined && !(s.realFraction >= 0 && s.realFraction <= 1))
    return 'realFraction';
  if (s.pasteFraction !== undefined && !(s.pasteFraction >= 0 && s.pasteFraction <= 1))
    return 'pasteFraction';
  if (s.mode !== 'mixed' && s.pasteFraction) return 'pasteFraction';
  return null;
}

/** 서버가 알려 준 학습 결과의 수를 사람이 읽을 모양으로 정리한다. 모르는 값은 null. */
export function countsOf(raw: unknown): SynthesisCounts | null {
  if (!raw || typeof raw !== 'object') return null;
  const o = raw as Record<string, unknown>;
  const n = (k: string) => (typeof o[k] === 'number' ? (o[k] as number) : undefined);
  const out: SynthesisCounts = {};
  for (const k of [
    'goodPhotos',
    'realDefectPhotos',
    'realDefectRegions',
    'realDefectPhotosWithoutRegions',
    'syntheticDefects',
    'pastedDefects',
  ] as const) {
    const v = n(k);
    if (v !== undefined) out[k] = v;
  }
  return Object.keys(out).length ? out : null;
}
