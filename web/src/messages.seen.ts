/**
 * 사진을 어떻게 보았는가에 관한 문구: 합격 앞의 안내, 검토를 열 때의 안내, 가장 작은 불량 크기 설정.
 * 용어는 messages.ts의 용어집을 따른다. 어느 문장도 합격이 어떤 크기의 불량이 없음을 확인한다고 말하지 않는다.
 */
import { percentText, type Sight } from './domain/neededScale';
import type { OriginalNotSeen } from './domain/stageView';
import type { PassReason } from './domain/passReasons';
import { passAgain } from './messages.inspect';
import { reviewFlow as RF } from './messages.review';

const reasonText = (reason: Exclude<PassReason, 'judgement'>, original: OriginalNotSeen): string =>
  reason === 'cover'
    ? '색 표시를 껐습니다. 가려졌던 부분을 확인하십시오.'
    : reason === 'part'
      ? '사진의 일부만 보았습니다. N으로 다음 부분을 보거나 0으로 전체 사진을 보십시오.'
      : reason === 'fast'
        ? '바로 앞의 합격 3장을 모두 1초 안에 확정했습니다. 사진을 다시 보십시오.'
        : original === 'loading'
          ? '원본을 받는 중입니다. 원본이 모두 보이면 다시 확인하십시오.'
          : original === 'preview-only'
            ? '이 화면은 미리 보기만 제공하므로 원본은 보지 못했습니다.'
            : '원본을 보지 못했습니다. ‘다시 받기’를 누르면 원본을 다시 받습니다.';

/**
 * 합격 앞의 안내 하나. judgement는 판정의 사유 문장으로, 무엇을 눌러야 하는지로 끝난다(passAgain).
 * 그 사유가 없으면 같은 말을 끝에 붙인다.
 */
export function passNotice(
  reasons: readonly PassReason[],
  original: OriginalNotSeen,
  judgement: string | null,
  { label = RF.passButton.label }: { label?: string },
): string {
  const seen = reasons.flatMap((r) => (r === 'judgement' ? [] : [reasonText(r, original)]));
  const again = `그래도 ${passAgain(label)}`;
  return [...seen, judgement ?? again].join(' ');
}

/** 사진의 도구 막대에 보이는 한 줄(short)과 그 풀이말(sentence). 배율은 도구 막대의 글자가 아니라 값에서 읽는다. */
export const sight = {
  sentence: (kind: Sight, fitted: number): string =>
    kind === 'unseen'
      ? '이 프로젝트의 가장 작은 불량은 이 크기에서 보이지 않습니다. 확대하여 확인하십시오.'
      : kind === 'hard'
        ? '이 프로젝트의 가장 작은 불량은 이 크기에서 알아보기 어렵습니다. 확대하여 확인하십시오.'
        : `사진이 화면에 맞게 ${percentText(fitted)}로 줄어 보입니다. 작은 불량은 확대해야 보입니다.`,
  /** 필요한 배율(크기를 모르면 100%)로 가는 단추 */
  enlarge: (scale: number) => `${percentText(scale)}로 확대`,
  short: (kind: Sight, fitted: number): string =>
    kind === 'unseen'
      ? '가장 작은 불량이 보이지 않는 크기'
      : kind === 'hard'
        ? '가장 작은 불량을 알아보기 어려운 크기'
        : `${percentText(fitted)}로 줄여 표시`,
  /** 담당자에게만: 크기를 정하는 곳 */
  where: '불량 크기 설정',
  whereTitle: '찾아야 하는 가장 작은 불량의 크기는 프로젝트 설정에서 정합니다.',
  /** 원본 크기를 받지 못한 사진 (받지 못한 조각의 ‘다시 받기’는 사진 보기에 있다) */
  retry: '다시 받기',
  retryTitle: '이 사진의 원본 크기를 다시 묻고 원본을 받습니다.',
} as const;

/** 운영 현황의 ‘필요한 배율을 알 수 없음’이 무슨 뜻인지 한 줄 */
export const unknownScaleMeaning =
  '가장 작은 불량의 크기가 정해지지 않아 충분히 확대하여 보았는지 알 수 없습니다.';

/** 프로젝트 설정: 찾아야 하는 가장 작은 불량 크기 */
export const smallestDefect = {
  title: '찾아야 하는 가장 작은 불량 크기',
  field: '크기(원본 사진의 픽셀)',
  help: '검토 화면이 이 크기의 불량을 알아볼 수 있는 배율을 안내합니다. 이름표에서 잰 크기와 다르면 작은 쪽을 씁니다. 비워 두면 이름표에서 잰 크기만 씁니다.',
  /** 화면 표시 배율과 브라우저 배율이 서로 상쇄되면 페이지가 가려낼 수 없다 (neededScale.ts) */
  browserZoom:
    '필요한 배율은 브라우저 배율 100%를 기준으로 계산합니다. 검토하는 동안 브라우저 배율을 100%로 두십시오.',
  labelled: (pixels: number) => `이름표 기준 가장 작은 불량: ${pixelText(pixels)} · `,
  /** 영역 이름표: 재지 않는 것 (smallest_defect.py의 mask_side) */
  notMeasured:
    '같은 사진에서 같은 유형의 더 큰 불량 옆에 있는 작은 불량은 재지 않습니다. 더 작은 불량을 찾아야 하면 크기를 직접 정하십시오.',
  measuring: '이름표에서 가장 작은 불량을 재는 중입니다.',
  notLabelled: '이름표에서 잰 크기가 없습니다. 위치나 영역을 표시하고 확인한 사진이 있어야 잽니다.',
  invalid: '1에서 10,000 사이의 정수를 입력하십시오.',
  save: '저장',
  saved: '저장했습니다.',
} as const;

/** 회전 박스의 짧은 변은 정수가 아닐 수 있다. 실제보다 크게 말하지 않게 내린다. */
const pixelText = (pixels: number) =>
  `${pixels < 10 ? Math.floor(pixels * 10) / 10 : Math.floor(pixels)}px`;
