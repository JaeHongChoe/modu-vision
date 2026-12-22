/**
 * 모델이 본 곳 (분류 모델의 근거 지도). 이상 영역 표시와 같은 조절 단추·같은 말투를 쓴다.
 * 표시는 판정을 돕는 그림일 뿐 불량의 위치가 아니며, 판정·점수·재검 순서·자동 합격을 바꾸지 않는다.
 */
import type { Explanation } from './api/types';

type Reason = NonNullable<Explanation['reasonCode']>;

export const explanation = {
  /** 크게 보기와 재검 화면의 켜고 끄는 단추 (이상 영역 표시와 같은 자리) */
  toggle: '모델이 본 곳 표시',
  /** 목록 위의 단추. 목록에서는 처음에 꺼 둔다. */
  listToggle: '목록 사진에 모델이 본 곳 표시',
  /** 화면에 늘 함께 보이는 한 문장 */
  note: '이 표시는 모델이 본 곳이며, 불량의 위치가 아닙니다.',
  alt: '모델이 본 곳',
  loading: '모델이 본 곳을 계산하는 중입니다.',
  imageFailed: '모델이 본 곳의 그림을 불러오지 못했습니다.',
  requestFailed: '모델이 본 곳을 확인하지 못했습니다. 다시 켜면 한 번 더 시도합니다.',
  reasons: {
    unsupported_model: '이 모델은 모델이 본 곳을 표시하지 않습니다.',
    model_missing: '검사에 쓴 모델을 찾을 수 없어 표시할 수 없습니다.',
    no_prediction: '판정하지 못한 사진은 표시할 수 없습니다.',
    unreadable: '사진을 열 수 없어 표시할 수 없습니다.',
    no_evidence: '이 사진에는 판정 쪽으로 뚜렷하게 기여한 곳이 없습니다.',
    time_limit: '제한 시간 안에 계산하지 못했습니다. 다시 켜면 한 번 더 시도합니다.',
    busy: '다른 사진을 계산하는 중입니다. 잠시 뒤 다시 켜십시오.',
    failed: '이 사진은 표시할 수 없습니다.',
  } satisfies Record<Reason, string>,
};
