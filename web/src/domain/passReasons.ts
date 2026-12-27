/**
 * 합격을 한 번 더 누르게 하는 사유. 한 장씩 확인, 두 사람 확인, 라인 확인이 이 한 곳을 함께 쓴다.
 *
 * 사유를 더할 때는 PASS_REASONS와 passReasons에 한 줄, messages.seen.ts에 그 문장만 더한다. 묻는 횟수와 안내는
 * 그대로다: 사유가 몇 가지든 안내는 하나이고 두 번째 누름에 기록한다. 불합격은 이 함수를 부르지 않는다.
 */
import type { StageValues } from './stageView';

/** 안내에 놓는 순서. 이름은 확정 기록에도 남는다 (영문 소문자와 -). */
export const PASS_REASONS = ['cover', 'part', 'original', 'judgement'] as const;
export type PassReason = (typeof PASS_REASONS)[number];

export interface PassFacts {
  /**
   * 누른 순간 사진 보기의 값. undefined면 사진 보기가 없는 화면이다(사진을 보관하지 않은 부품).
   * null이면 있어야 할 값을 읽지 못했다: 무엇을 보았는지 모르므로 원본을 보지 못한 것으로 친다.
   */
  view: Pick<StageValues, 'partNeverSeenAtThisScale' | 'originalNotSeen'> | null | undefined;
  /** 판정의 사유: 모델이나 앞선 사람의 판정과 다르게 합격으로 확정한다 (passAsksTwice, 라인 확인은 언제나) */
  judgement: boolean;
  cover?: boolean;
}

export function passReasons({ view, judgement, cover = false }: PassFacts): PassReason[] {
  const holds: Record<PassReason, boolean> = {
    cover,
    part: view?.partNeverSeenAtThisScale === true,
    original: view === null || (view !== undefined && view.originalNotSeen !== null),
    judgement,
  };
  return PASS_REASONS.filter((reason) => holds[reason]);
}
