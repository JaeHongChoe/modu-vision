/**
 * 검출·영역 분할 결과를 10초에 읽게 하는 판단. 서버 계약의 값만 쓴다 (docs/rebuild/api-v2.md
 * "검출·분할의 사전학습 기록과 검증 재현율"):
 * - validationRecall은 시험 사진이 있으면 시험 사진, 없으면 검증 사진에서 잰 값이다.
 * - validationRecall.photo: 불량 사진 중 정답 위치를 하나 이상 찾은 사진 {hit, total, rate}
 * - validationRecall.object: 정답 박스·영역 중 찾은 것 {hit, total, rate}
 * - pretrainedWeights: {used, reason: file_missing | hash_mismatch | disabled | null}
 * 계약 값이 없는 이전 서버만 종류별 found·missed와 trainingOptions.pretrained로 계산한다.
 * 결과는 제목 하나, 검증에서 확인한 점과 추가로 확인할 점, 다음 할 일 하나다.
 */

export interface RecallCount {
  hit: number;
  total: number;
  rate: number | null;
}

export type PretrainedState =
  | 'used'
  | 'approval_missing'
  | 'file_missing'
  | 'hash_mismatch'
  | 'disabled'
  | 'server_disabled'
  | 'unsupported'
  | 'off';

/** 검증에서 확인한 사진·위치·추가 표시와 평가하지 못한 항목 */
export type ReadingItem =
  | { kind: 'photo'; hit: number; total: number }
  | { kind: 'object'; hit: number; total: number }
  | { kind: 'falseMarks'; count: number; noisy: boolean }
  | { kind: 'noGood' };

export type NextStep =
  | 'boxLimit'
  | 'pretrainedApproval'
  | 'pretrainedFile'
  | 'pretrainedHash'
  | 'pretrainedOn'
  | 'pretrainedServer'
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
  /** 불량 사진 중 위치를 하나라도 찾은 사진의 비율이 낮다. 다음 할 일이 사전 학습 설정이어도 검사를 시작하지 않는다. */
  photoWeak: boolean;
  photo: RecallCount | null;
  object: RecallCount | null;
  falseMarks: number | null;
  /** null: 서버가 사전 학습 여부를 기록하지 않았다 */
  pretrained: PretrainedState | null;
  reliable: ReadingItem[];
  unreliable: ReadingItem[];
  next: NextStep | null;
  /** 수치를 잰 사진. 시험 사진이 있으면 시험 사진이다 */
  split: 'val' | 'test';
  /** 제목과 경고 띠를 바꿀 만큼 약하다 (찾은 비율이 낮거나, 사전 학습 파일을 쓰지 못한 것이 다음 할 일이다) */
  weak: boolean;
  /** 박스 수가 한도를 넘어 평가를 마치지 못했다. 다음 할 일이 사전 학습이어도 수치는 없다 */
  incomplete: boolean;
}

/** 확인이 필요한 수치를 나누는 참고값이며 자동 합격 기준과는 무관하다. */
export const RELIABLE = 0.8;
export const PHOTO_LOCATION_TARGET = 0.7;

type PerClass = Record<string, { found: number; missed: number; false?: number }>;

export interface DenseInput {
  model?: unknown;
  /** 수치를 잰 사진 (없으면 검증 사진) */
  split?: 'val' | 'test';
  incomplete?: boolean;
  validationGood?: number;
  validationRecall?: { photo?: RecallCount | null; object?: RecallCount | null } | null;
  pretrainedRequired?: boolean;
  /**
   * 서버가 이 모델로 검사하지 못하게 하는 이유. null이면 허용한다. 운영 모델 지정도 같은 답으로 거절한다.
   * undefined(가짜 서버)일 때만 아래의 insufficientLocalization과 사진 비율로 이 화면이 판단한다.
   */
  inspectionRefusal?: {
    reason: 'box_limit' | 'few_located' | 'few_photos' | 'evaluation_unreadable';
  } | null;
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

/** 사전 학습을 선택할 수 없는 회전 박스 모델의 'disabled'는 사용자가 끈 설정이 아니다. */
export function recordedPretraining(input: DenseInput | undefined): PretrainedState | null {
  if (!input) return null;
  const w = input.pretrainedWeights;
  if (input.pretrainedRequired && w?.used !== false) return 'approval_missing';
  if (w?.used) return 'used';
  if (input.model === 'oriented_yolox_tiny') return 'unsupported';
  if (w) {
    if (
      w.reason === 'file_missing' ||
      w.reason === 'hash_mismatch' ||
      w.reason === 'disabled' ||
      w.reason === 'server_disabled'
    )
      return w.reason;
    return 'off';
  }
  if (input.legacyPretrained === false) return 'off';
  if (input.legacyPretrained === true) return 'used';
  return null;
}

/** 학습 때 파일을 썼어도 지금 운영 승인을 확인하지 못하면 지정할 수 없습니다. */
export const pretrainingBlocks = (model?: DenseInput) =>
  model?.pretrainedRequired === true || model?.pretrainedWeights?.used === false;

/** 파일이 있어도 설정이나 모델 자체가 사용을 막으면 파일 등록으로 안내하지 않는다. */
export const registrationHelps = (cause?: PretrainedState | null) =>
  cause !== 'approval_missing' &&
  cause !== 'server_disabled' &&
  cause !== 'unsupported' &&
  cause !== 'disabled';

/**
 * 다음 할 일의 순서는 여기 한 곳에서 정한다 (R792). 승인 기록이나 파일이 없거나 서버가 사전 학습을 꺼 두었으면 이름표를 고쳐
 * 다시 학습해도 운영 검사에 쓸 수 없으므로, 모델이 무엇을 놓쳤든 평가를 마치지 못했든 그것이 먼저다. 사람이 끈 설정과 까닭을 모르는
 * 경우는 결과가 약할 때만 앞선다. 첫 카드(DecisionStrip)의 까닭과 다음 학습도 이 순서를 따른다.
 */
const ALWAYS_FIRST: Partial<Record<PretrainedState, NextStep>> = {
  approval_missing: 'pretrainedApproval',
  file_missing: 'pretrainedFile',
  hash_mismatch: 'pretrainedHash',
  server_disabled: 'pretrainedServer',
};
const FIRST_IF_WEAK: Partial<Record<PretrainedState, NextStep>> = {
  disabled: 'pretrainedOn',
  off: 'pretrainedOff',
};
export const pretrainingFirst = (
  state: PretrainedState | null | undefined,
  weak: boolean,
): NextStep | null =>
  (state && (ALWAYS_FIRST[state] ?? (weak ? FIRST_IF_WEAK[state] : undefined))) || null;

export function denseReading(input: DenseInput): DenseReading | null {
  const split = input.split ?? 'val';
  if (input.incomplete) {
    const cause = recordedPretraining(input);
    return {
      split,
      incomplete: true,
      recall: null,
      photoWeak: false,
      photo: null,
      object: null,
      falseMarks: null,
      pretrained: cause,
      reliable: [],
      unreliable: [],
      next: pretrainingFirst(cause, true) ?? 'boxLimit',
      weak: true,
    };
  }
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
  const pretrained = recordedPretraining(input);
  const rate = object?.rate ?? null;
  const refusal = input.inspectionRefusal;
  const recall =
    rate === null
      ? null
      : object!.hit === 0
        ? 'zero'
        : (
              refusal === undefined
                ? input.insufficientLocalization === true
                : refusal?.reason === 'few_located'
            )
          ? 'low'
          : null;
  const scratch = pretrained !== null && pretrained !== 'used';
  if (!object?.total && !scratch) return null;

  const reliable: ReadingItem[] = [];
  const unreliable: ReadingItem[] = [];
  const place = (item: ReadingItem, ok: boolean) => (ok ? reliable : unreliable).push(item);
  if (photo && photo.total > 0)
    place(
      { kind: 'photo', hit: photo.hit, total: photo.total },
      (photo.rate ?? 0) >= PHOTO_LOCATION_TARGET,
    );
  if (object && object.total > 0)
    place({ kind: 'object', hit: object.hit, total: object.total }, (object.rate ?? 0) >= RELIABLE);
  // 추가 검출은 늘 확인한다. 정답과 짝이 맞은 수보다 많으면 다음 할 일에도 반영한다.
  const noisy = falseMarks !== null && falseMarks > 0 && falseMarks > (object?.hit ?? 0);
  if (falseMarks !== null && falseMarks > 0)
    unreliable.push({ kind: 'falseMarks', count: falseMarks, noisy });
  if (input.validationGood === 0) unreliable.push({ kind: 'noGood' });

  const photoWeak =
    refusal === undefined
      ? !!photo && photo.total > 0 && (photo.rate ?? 0) < PHOTO_LOCATION_TARGET
      : refusal?.reason === 'few_photos';
  const objectWeak = !!object && object.total > 0 && (object.rate ?? 0) < RELIABLE;
  const next: NextStep | null =
    pretrainingFirst(pretrained, !!recall || objectWeak || photoWeak) ??
    (recall || photoWeak ? 'recall' : objectWeak ? 'checkLocations' : noisy ? 'falseMarks' : null);
  return {
    split,
    incomplete: false,
    recall,
    photoWeak,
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
