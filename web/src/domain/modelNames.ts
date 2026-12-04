/**
 * 모델 이름을 사람이 읽는 말로. 서버의 카탈로그가 표시 이름을 주면 그것을 쓰고,
 * 없으면 알려진 식별자에 한국어 이름을 붙인다. 식별자는 보조 글자로 남긴다.
 */
import { training as M } from '../messages';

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
  oriented_yolox_tiny: '회전 박스 탐지',
  rfdetr_nano_obb: 'RF-DETR Nano 회전 박스',
  segnext_t: '영역 분할 경량형',
  segnext_s: '영역 분할 표준형',
  patch_resnet18: '원본 패치 경량형',
  patch_resnet34: '원본 패치 표준형',
  patch_dinov2_s: '원본 패치 DINOv2 소형',
  patch_dinov2_b: '원본 패치 DINOv2 기본형',
  'resnet18.a1_in1k': '정상 참조 경량형',
  'resnet34.a1_in1k': '정상 참조 정밀형',
};

export function modelName(
  id: string | null | undefined,
  catalogue?: readonly { model: string; displayName?: string | null }[],
): ModelName {
  if (!id) return { primary: M.modelUnknown, secondary: null };
  const given = catalogue?.find((m) => m.model === id)?.displayName?.trim();
  const primary = given || KNOWN[id] || id;
  return { primary, secondary: primary === id ? null : id };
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
