import type { PrelabelBudgetRow } from '../../api';

/**
 * 고른 기준이 검증 사진에서 찾은 불량보다 잘못된 박스를 더 많이 냈는가. 두 수는 서버가 검증 사진에서 센 값이다
 * (사진당 평균 × 사진 수, 찾은 비율 × 정답 박스 수). 새 기준값을 만들지 않으며, 둘 중 하나라도 모르면 말하지 않는다.
 */
export function mostlyWrong(
  row: PrelabelBudgetRow,
  validationPhotos: number | undefined,
  truthBoxes: number | undefined,
): { wrong: number; found: number } | null {
  if (row.threshold === null || !validationPhotos || !truthBoxes) return null;
  const wrong = Math.round(row.falsePerPhoto * validationPhotos);
  const found = Math.round(row.pointingRecall * truthBoxes);
  return wrong > found ? { wrong, found } : null;
}
