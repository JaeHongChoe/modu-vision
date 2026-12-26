import { num } from './domain/num';

/**
 * 결과 화면, 운영 모델 지정 창, 모델 비교에 더한 문구. 용어는 messages.ts의 용어집을 따른다.
 */
export const sfResult = {
  /** 이상 영역 결과의 판정 기준: 합격이 쉬워지는 변경과 자동 값으로 되돌리기 앞의 확인 */
  looser: {
    title: '합격이 쉬워지는 기준을 적용하시겠습니까?',
    resetTitle: '판정 기준을 자동 값으로 되돌리시겠습니까?',
    change: (before: string, after: string) => `판정 기준: ${before} → ${after}.`,
    more: (photos: number, total: number) =>
      `저장된 시험·검증 사진 ${num(total)}장 중 합격 후보가 ${num(photos)}장 늘어납니다.`,
    none: (total: number) =>
      `저장된 시험·검증 사진 ${num(total)}장에서는 합격 후보가 늘어나지 않습니다.`,
    defects: (n: number) => `늘어나는 사진 중 불량 사진이 ${num(n)}장 있습니다.`,
    risk: '합격 후보 범위가 넓어져 불량을 놓칠 수 있습니다.',
    unknown:
      '되돌릴 자동 값을 이 화면에서 계산할 수 없어 합격 후보가 몇 장 늘어나는지 표시하지 못합니다. 합격이 쉬워져 불량을 놓칠 수 있습니다.',
    accept: '변경한 기준 적용',
  },
  /** 읽기 정확도: 반올림하면 0.0%나 100.0%가 되는 값. 인쇄한 보고서(report_cover.percent)와 같은 말이다 */
  rate: { belowPointOne: '0.1% 미만', overNinetyNine: '99.9% 초과' },
  /** 지정 창: 경고가 없어 사유를 비워 둘 수 있을 때의 이름 */
  reasonOptional: '지정 사유 (선택)',
  /** 모델 비교: 비교 묶음이 달라 비교할 수 없을 때의 다른 길 */
  fixedPhotos: {
    link: '고정한 사진으로 모델 비교',
    note: '평가 사진을 고정한 뒤 학습한 모델만 나타납니다.',
  },
} as const;
