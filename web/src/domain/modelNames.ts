/**
 * 모델 이름을 사람이 읽는 말로. 서버의 카탈로그가 표시 이름을 주면 그것을 쓰고,
 * 없으면 알려진 식별자에 한국어 이름을 붙인다. 내부 식별자는 화면 본문에 보이지 않고
 * 관리자의 지원 문의용 접힘(SupportIds)에만 남는다.
 *
 * 학습한 모델 하나를 가리키는 이름은 modelTitle 하나다. 서버가 보고서·CSV·지정 이력·결정 기록에 쓰는
 * 이름(display_names.model_reference)과 같은 규칙이고, 모델을 구별해야 하는 곳에는 modelNumber를 함께 보인다.
 */
import { training as M } from '../messages';
import { formatUnix } from './format';

export interface ModelName {
  /** 앞세우는 이름 */
  primary: string;
  /** 보조 글자: 식별자 (앞세운 이름과 같으면 없음) */
  secondary: string | null;
}

const KNOWN: Record<string, string> = {
  frozen_resnet18: '빠른 분류',
  efficientnet_b0: '분류 경량형',
  efficientnet_b3: '분류 정밀형',
  yolox_tiny: '위치 검출 경량형',
  yolox_s: '위치 검출 표준형',
  oriented_yolox_tiny: '회전 박스 검출',
  rfdetr_nano_obb: 'RF-DETR Nano 회전 박스',
  segnext_t: '영역 분할 경량형',
  segnext_s: '영역 분할 표준형',
  patch_resnet18: '원본 패치 경량형',
  patch_resnet34: '원본 패치 표준형',
  patch_dinov2_s: '원본 패치 DINOv2 소형',
  patch_dinov2_b: '원본 패치 DINOv2 기본형',
  'resnet18.a1_in1k': '정상 참조 경량형',
  'resnet34.a1_in1k': '정상 참조 정밀형',
  'wide_resnet50_2.racm_in1k': '정상 참조 GPU 표준형',
};

export function modelName(
  id: string | null | undefined,
  catalogue?: readonly { model: string; displayName?: string | null }[],
): ModelName {
  if (!id) return { primary: M.modelUnknown, secondary: null };
  const given = catalogue?.find((m) => m.model === id)?.displayName?.trim();
  // 모르는 식별자도 본문에는 내보내지 않는다: 일반 이름을 앞세우고 식별자는 보조(지원 문의용)로 둔다.
  return { primary: given || KNOWN[id] || M.modelGeneric, secondary: id };
}

/**
 * 짧은 모델 번호: 서버 작업 번호에서 job_ 접두어(job_ocr_, job_enhance_ 포함)를 뺀 앞 6자리.
 * 서버의 보고서·CSV·모델 묶음 안내(display_names.model_number)와 같은 규칙이다.
 */
export function modelNumber(id: string | null | undefined): string {
  return (id ?? '').replace(/^job_(?:[a-z]+_)*/, '').slice(0, 6);
}

/** 비교 링크에는 한 프로젝트에서 동시에 고를 수 있는 서로 다른 모델 번호만 담습니다. */
export function comparisonIds(ids: unknown[]): string[] | null {
  if (ids.length < 2 || ids.length > 5 || new Set(ids).size !== ids.length) return null;
  return ids.every((id): id is string => typeof id === 'string' && /^[\w-]{1,128}$/.test(id))
    ? ids
    : null;
}

/** 후보 여러 개를 한 번에 학습한 기록은 개별 모델 대신 그 학습의 번호를 쓴다. */
export function trainingRunNumber(id: string): string {
  return modelNumber(id.replace(/^search_/, ''));
}

export interface NamedModel {
  id?: string | null;
  /** 서버가 지은 표시 이름 (사용자가 붙인 이름, 없으면 레시피 이름 · 만든 시각) */
  displayName?: string | null;
  /** 사용자가 붙인 이름 */
  name?: string | null;
  /** 레시피(카탈로그 식별자) */
  model?: string | null;
  /** 만든 시각 (Unix 초) */
  createdAt?: number | null;
}

/**
 * 학습한 모델 하나의 이름. 서버가 지은 이름을 그대로 쓰고, 이전 서버처럼 없으면 같은 규칙
 * (사용자가 붙인 이름, 없으면 "레시피 이름 · 만든 시각")으로 짓는다. 이름을 알 수 없으면 모델 번호로 부른다.
 */
export function modelTitle(
  item: NamedModel | null | undefined,
  catalogue?: readonly { model: string; displayName?: string | null }[],
): string {
  if (!item) return M.modelUnknown;
  const given = item.displayName?.trim() || item.name?.trim();
  if (given) return given;
  if (!item.model && item.id) return M.modelByNumber(modelNumber(item.id));
  const base = modelName(item.model, catalogue).primary;
  const when = formatUnix(item.createdAt);
  return when ? `${base} · ${when}` : base;
}

/** 같은 시각이나 같은 이름의 후보도 선택·확인할 수 있도록 목록의 번호를 같이 읽는다. */
export function numberedModelTitle(
  item: NamedModel & { id: string },
  catalogue?: readonly { model: string; displayName?: string | null }[],
): string {
  const title = modelTitle(item, catalogue);
  const number = modelNumber(item.id);
  return title === M.modelByNumber(number) ? title : `${title} · ${M.modelNumber(number)}`;
}

/** 서버가 준 이름이 없을 수 있는 기록(지정 이력 등): 이름, 없으면 "모델 번호 …" */
export function recordedModelName(name: string | null | undefined, id: string): string {
  return name?.trim() || M.modelByNumber(modelNumber(id));
}

const OPTION_VALUES: Record<string, Record<string, string>> = {
  featureBudget: { 1: '기존 저장량', 2: '확대 저장량(메모리 여유 시)' },
  augmentation: { none: '없음', standard: '표준', strong: '강하게' },
  inputMode: { auto: '자동', whole: '전체 사진', tile: '타일', combined: '함께' },
};

/** 목록에서 고르는 설정 값을 한국어로 (모르는 값은 그대로) */
export function optionValueLabel(key: string, value: string | number): string {
  const s = String(value);
  return OPTION_VALUES[key]?.[s] ?? s;
}
