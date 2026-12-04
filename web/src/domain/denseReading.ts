/**
 * 검출·영역 분할 결과를 10초에 읽게 하는 판단. 서버 계약의 값만 쓴다 (docs/rebuild/api-v2.md
 * "검출·분할의 사전학습 기록과 검증 재현율"):
 * - validationRecall.photo: 검증 불량 사진 중 정답 위치를 하나 이상 찾은 사진 {hit, total, rate}
 * - validationRecall.object: 검증의 정답 박스·영역 중 찾은 것 {hit, total, rate}
 * - pretrainedWeights: {used, reason: file_missing | hash_mismatch | disabled | null}
 * 계약 값이 없는 이전 서버만 종류별 found·missed와 trainingOptions.pretrained로 계산한다.
 * 결과는 제목 하나, 믿을 수 있는 것과 믿기 어려운 것, 다음 할 일 하나다.
 */

export interface RecallCount {
  hit: number;
  total: number;
  rate: number | null;
}

export type PretrainedState = 'used' | 'file_missing' | 'hash_mismatch' | 'disabled' | 'off';

/** 사실 한 줄: 사진 단위로 알아봄, 결함 하나하나의 위치, 없는 결함 표시 */
export type ReadingItem =
  | { kind: 'photo'; hit: number; total: number }
  | { kind: 'object'; hit: number; total: number }
  | { kind: 'falseMarks'; count: number };

export type NextStep =
  | 'pretrainedFile'
  | 'pretrainedHash'
  | 'pretrainedOn'
  | 'pretrainedOff'
  | 'recall'
  | 'falseMarks'
  | 'checkLocations';

export interface DenseReading {
  /**
   * 결함 하나하나 기준. zero: 하나도 찾지 못함, low: 서버가 위치를 충분히 찾지 못했다고 판단함
   * (자동 합격 근거의 reason = insufficient_localization), null: 그 밖. 기준값은 서버가 정한다.
   */
  recall: 'zero' | 'low' | null;
  photo: RecallCount | null;
  object: RecallCount | null;
  falseMarks: number | null;
  /** null: 서버가 사전 학습 여부를 기록하지 않았다 */
  pretrained: PretrainedState | null;
  reliable: ReadingItem[];
  unreliable: ReadingItem[];
  next: NextStep | null;
  /** 제목과 경고 띠를 바꿀 만큼 약하다 (찾은 비율이 낮거나, 사전 학습 파일을 쓰지 못한 것이 다음 할 일이다) */
  weak: boolean;
}

/** 이 비율 이상이어야 "믿을 수 있는 것"에 둔다. 아래는 "믿기 어려운 것" */
export const RELIABLE = 0.8;

type PerClass = Record<string, { found: number; missed: number; false?: number }>;

export interface DenseInput {
  validationRecall?: { photo?: RecallCount | null; object?: RecallCount | null } | null;
  pretrainedWeights?: { used: boolean; reason?: string | null } | null;
  /** 이전 서버: 학습 설정의 pretrained (false면 사전 학습 없이) */
  legacyPretrained?: unknown;
  /** 종류별 찾음·놓침·없는 표시 (검증 사진). 없는 표시 수와 이전 서버의 계산에 쓴다 */
  perClass?: PerClass | null;
  /**
   * 서버의 위치 판정: true면 서버가 이 모델의 위치 적중이 자기 기준 이하라고 판단했다(insufficient_localization).
   * false면 아니라고 판단했다. 근거가 없으면 undefined이고, 그때는 0일 때만 제목을 바꾼다.
   */
  insufficientLocalization?: boolean;
  /** 이전 서버의 사진 단위 값 (검출 defectivePhotos·photosWithMatchedDefect, 분할은 검증 행에서 센 값) */
  legacyPhoto?: { hit: number; total: number } | null;
}

const count = (hit: number, total: number): RecallCount => ({
  hit,
  total,
  rate: total > 0 ? hit / total : null,
});

function pretrainedState(input: DenseInput): PretrainedState | null {
  const w = input.pretrainedWeights;
  if (w) {
    if (w.used) return 'used';
    if (w.reason === 'file_missing' || w.reason === 'hash_mismatch' || w.reason === 'disabled')
      return w.reason;
    return 'off';
  }
  if (input.legacyPretrained === false) return 'off';
  if (input.legacyPretrained === true) return 'used';
  return null;
}

export function denseReading(input: DenseInput): DenseReading | null {
  let found = 0;
  let missed = 0;
  let falseMarks: number | null = null;
  for (const c of Object.values(input.perClass ?? {})) {
    found += c.found;
    missed += c.missed;
    if (typeof c.false === 'number') falseMarks = (falseMarks ?? 0) + c.false;
  }
  const contract = input.validationRecall;
  const object: RecallCount | null =
    contract?.object ?? (input.perClass ? count(found, found + missed) : null);
  const photo: RecallCount | null =
    contract && 'photo' in contract
      ? (contract.photo ?? null)
      : input.legacyPhoto
        ? count(input.legacyPhoto.hit, input.legacyPhoto.total)
        : null;
  const pretrained = pretrainedState(input);
  const rate = object?.rate ?? null;
  const recall =
    rate === null
      ? null
      : object!.hit === 0
        ? 'zero'
        : input.insufficientLocalization === true
          ? 'low'
          : null;
  const scratch = pretrained !== null && pretrained !== 'used';
  if (!object?.total && !scratch) return null;

  const reliable: ReadingItem[] = [];
  const unreliable: ReadingItem[] = [];
  const place = (item: ReadingItem, ok: boolean) => (ok ? reliable : unreliable).push(item);
  if (photo && photo.total > 0)
    place({ kind: 'photo', hit: photo.hit, total: photo.total }, (photo.rate ?? 0) >= RELIABLE);
  if (object && object.total > 0)
    place({ kind: 'object', hit: object.hit, total: object.total }, (object.rate ?? 0) >= RELIABLE);
  // 맞게 찾은 것보다 없는 결함 표시가 많으면 표시를 믿기 어렵다
  const noisy = falseMarks !== null && falseMarks > 0 && falseMarks > (object?.hit ?? 0);
  if (falseMarks !== null && falseMarks > 0)
    place({ kind: 'falseMarks', count: falseMarks }, !noisy);

  const photoWeak = !!photo && photo.total > 0 && (photo.rate ?? 0) < RELIABLE;
  const objectWeak = !!object && object.total > 0 && (object.rate ?? 0) < RELIABLE;
  const next: NextStep | null =
    pretrained === 'file_missing'
      ? 'pretrainedFile'
      : pretrained === 'hash_mismatch'
        ? 'pretrainedHash'
        : pretrained === 'disabled' && (recall || objectWeak || photoWeak)
          ? 'pretrainedOn'
          : pretrained === 'off' && (recall || objectWeak || photoWeak)
            ? 'pretrainedOff'
            : recall || photoWeak
              ? 'recall'
              : objectWeak
                ? 'checkLocations'
                : noisy
                  ? 'falseMarks'
                  : null;
  return {
    recall,
    photo,
    object,
    falseMarks,
    pretrained,
    reliable,
    unreliable,
    next,
    weak: recall !== null || (next?.startsWith('pretrained') ?? false),
  };
}
