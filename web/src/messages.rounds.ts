/**
 * 모든 사진에 같은 답을 내는 모델: 그런 회차뿐이라 학습이 실패로 끝났을 때와, 모델 비교표에 그런 모델이 있을 때의 문장.
 * 용어는 messages.ts 첫머리의 용어집을 따른다.
 */
import { num } from './domain/num';

export const rounds = {
  /**
   * 남길 회차가 없어 실패한 학습. 서버(backend/engine/training_rounds.py)가 원인과 할 일을 이어
   * 한 줄로 보낸다. 할 일은 사전 학습 파일 없이 시작했는지에 따라 다르다. 실패 까닭의 code가 생기면 원인과 할 일을 나누어 보인다.
   */
  failure: {
    reason: '학습하지 못했습니다. 양품과 불량을 가려낸 회차가 없어 보관할 모델이 없습니다.',
    nextFromNothing:
      '이 학습은 사전 학습 파일 없이 진행했습니다. 먼저 관리자에게 파일 설치를 요청하십시오. 관리자는 ‘고급 학습’의 모델 목록에서 설치 상태를 확인할 수 있습니다. 그다음 이름표를 확인하고 양품과 불량의 차이가 분명한 사진을 늘려 다시 학습하십시오. 그래도 같으면 학습 강도를 ‘꼼꼼하게’로 정하십시오.',
    nextFromWeights:
      '이름표를 확인하고 양품과 불량의 차이가 분명한 사진을 늘려 다시 학습하십시오. 그래도 같으면 학습 강도를 ‘꼼꼼하게’로 정하십시오.',
  },
  compare: {
    order: '놓친 불량이 적은 순서이고, 같으면 과검출, 재검이 적은 순서입니다.',
    criterionOrder:
      '저장한 판정 기준에서 놓친 불량이 적은 순서입니다. 같으면 과검출, 재검이 적은 순서입니다.',
    lastPlace: '양품을 모두 불량으로 본 모델은 놓친 불량이 적어도 맨 아래에 둡니다.',
    everyGood: (goods: number) =>
      goods === 1 ? '양품 1장을 불량으로 봄' : `양품 ${num(goods)}장을 모두 불량으로 봄`,
    fewestRejects: '동률 중 과검출 최소',
    reviewMostly: (name: string, review: number, total: number) =>
      `‘${name}’ 모델은 비교한 ${num(total)}장 중 ${num(review)}장을 재검으로 보냈습니다.`,
    reviewAdvice: '놓친 불량 수와 함께 사람이 확인해야 하는 장수도 살펴보십시오.',
  },
} as const;
