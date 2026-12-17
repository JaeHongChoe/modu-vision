import { exactThreshold } from './thresholdText';

/** 표시 자릿수 때문에 사진 점수가 기준의 반대편처럼 보이지 않도록 합니다. */
export const patchThreshold = (value: number) => exactThreshold(value, 3);

export function patchScore(value: number, threshold?: number | null) {
  const rounded = value.toFixed(3);
  return threshold != null && value >= threshold !== Number(rounded) >= threshold
    ? String(value)
    : rounded;
}
