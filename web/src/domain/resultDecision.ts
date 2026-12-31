/**
 * 결과 화면 맨 위의 판단 요약: 품질 담당자가 먼저 읽는 세 가지(쓸 수 있는가, 무엇을 놓치는가, 사람이 얼마나 확인하는가).
 * 화면마다 따로 정하지 않고 여기서 한 번만 정한다. 판단은 보수적이다: 놓친 불량이 있거나 근거가 모자라면
 * "지정할 수 있음"으로 쓰지 않고, 검사 금지(약한 위치, 사전 학습 파일 없음)이면 모델 개선으로 이끈다.
 */

import type { RoutingForecast } from '../api/routingForecast';

export type DecisionVerdict = 'ready' | 'caution' | 'held' | 'improve';

export function decisionVerdict(input: {
  /** 이 모델로 검사하지 말아야 한다 (domain/nextStep.inspectionBlock이 null이 아님, 또는 약한 결과) */
  forbidden: boolean;
  modelUse?: RoutingForecast['modelUse'];
  /** 검증에서 놓친 불량 수 (모르면 undefined) */
  missed: number | undefined;
  /** 자동 합격 보류 중 */
  held: boolean;
  /** 비교할 검증 불량이 없다 */
  noDefects?: boolean;
}): DecisionVerdict {
  if (input.forbidden || input.modelUse?.code === 'not_usable') return 'improve';
  if (input.modelUse && input.modelUse.code !== 'usable') return 'caution';
  if ((input.missed ?? 0) > 0 || input.noDefects) return 'caution';
  if (input.held || input.missed === undefined) return 'held';
  return 'ready';
}

/**
 * 놓친 불량의 비율을 퍼센트 글자로 (소수 한 자리, 0과 100은 정수). 놓친 비율을 실제보다 작게 쓰지 않도록 늘 올린다.
 * 하나라도 찾았으면 100%라고 쓰지 않는다. 놓친 불량의 비율을 적는 곳은 모두 이 함수를 쓴다.
 */
export function shareText(part: number, whole: number): string {
  if (whole <= 0) return '—';
  if (part <= 0) return '0%';
  if (part >= whole) return '100%';
  if (part * 1000 < whole) return '0.1% 미만';
  // 1 / 8 = 12.5%처럼 딱 떨어지는 값이 계산 오차로 한 칸 올라가지 않게 한다
  const tenths = Math.ceil((part * 1000) / whole - 1e-9);
  return tenths >= 1000 ? '99.9% 초과' : `${(tenths / 10).toFixed(1)}%`;
}

/**
 * 찾은 불량의 비율을 퍼센트 글자로 (소수 한 자리, 0과 100은 정수). 실제보다 많이 찾았다고 쓰지 않도록 늘 내린다.
 * 하나라도 놓쳤으면 100%라고 쓰지 않는다. 서버가 0~1의 비율만 줄 때는 전체를 1로 넘긴다.
 */
export function foundText(part: number, whole: number): string {
  if (whole <= 0) return '—';
  if (part <= 0) return '0%';
  if (part >= whole) return '100%';
  // 0.29 * 1000 = 290처럼 딱 떨어지는 값이 계산 오차로 한 칸 내려가지 않게 한다
  const tenths = Math.floor((part * 1000) / whole + 1e-9);
  return tenths < 1 ? '0.1% 미만' : `${(tenths / 10).toFixed(1)}%`;
}

/**
 * 평가 사진에 양품이 있는지 모르는가. 서버는 정답을 모르는 사진이 있으면 good을 비운다.
 * 이전 기록의 0장은 같은 평가의 모델 판단이 양품을 세었으면 없다는 뜻이 아니다.
 */
export function goodUnknown(forecast?: RoutingForecast | null): boolean {
  const ev = forecast?.evaluation;
  const use = forecast?.modelUse;
  if (!ev || !(ev.photos > 0)) return false;
  if (ev.good === null) return true;
  return ev.good === 0 && (use?.good ?? 0) > 0 && (use?.split == null || use.split === ev.split);
}

/** 이미 반올림한 하루 장수를 다시 환산하면 적은 검사량에서 크게 왜곡된다. */
export function reviewLoad(forecast?: RoutingForecast | null) {
  const ev = forecast?.evaluation;
  const daily = forecast?.daily;
  const all =
    (forecast?.auditPercent === 100 || (forecast?.held === true && ev?.review === ev?.photos)) &&
    ev?.personShare === 1 &&
    ev.personShareLow === 1 &&
    ev.personShareHigh === 1;
  // 모두 확인하도록 정한 경우에만 양품이나 불량이 빠진 평가로도 확인량을 안다.
  if (
    !all &&
    !goodUnknown(forecast) &&
    ev &&
    ev.photos > 0 &&
    (ev.good === 0 || ev.good === ev.photos)
  ) {
    const gap = ev.good === 0 ? ('good' as const) : ('defect' as const);
    return { per: null, all, gap };
  }
  const per =
    ev?.personShare != null && ev.photos > 0
      ? perThousand(ev.personShare, 1)
      : daily
        ? perThousand(daily.toPerson, daily.photos)
        : null;
  return { per, all };
}

/** 하루 검사량 중 사람이 확인하는 몫을 1,000장당 장수로 */
export function perThousand(toPerson: number, photos: number): number | null {
  if (!(photos > 0)) return null;
  return Math.round((toPerson / photos) * 1000);
}
