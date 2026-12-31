/** 확인 화면: 지금 무엇을 기다리고 다음에 어디로 가는지. 용어는 messages.ts의 용어집을 따른다. */
import { num } from './domain/num';

export const reviewNext = {
  /** 이견 정리를 기록한 뒤. n은 지금 맡아 정리할 수 있는 이견이 있는 사진의 수다. */
  disputesLeft: (n: number) => `의견이 갈린 사진이 ${num(n)}장 남아 있습니다.`,
  disputesReading: '의견이 갈린 사진이 몇 장 남았는지 확인하는 중입니다.',
  disputesFailed: '의견이 갈린 사진이 몇 장 남았는지 확인하지 못했습니다.',
  noDispute: '맡아서 정리할 의견이 갈린 사진이 더 없습니다.',
  nextDispute: '의견이 갈린 다음 사진',
  /** 이 사진에 다른 의견을 기록한 사람에게만 */
  ownDifference: '이 사진에 직접 다른 의견을 기록했습니다. 담당자의 이견 정리를 기다립니다.',
  /** 합격인데 사본이 다른 폴더에 있는 사진: 끝내는 일은 누가 합격으로 확정했는지에 따라 다르다 */
  copyAway: (folder: string, act: 'pass' | 'again' | 'other') =>
    `합격이지만 사본이 ${folder} 폴더에 있습니다. ${
      {
        pass: '사진과 부품을 확인하고 합격이 맞으면 합격으로 확정하십시오.',
        again: '사진과 부품을 확인하고 합격이 맞으면 확정을 되돌린 뒤 다시 합격으로 확정하십시오.',
        other:
          '확정한 사람이 되돌리고 다시 확정하거나, 다른 의견으로 기록한 뒤 이견 정리와 다른 한 사람의 합격 확인을 받아야 합니다.',
      }[act]
    } 그러면 서버가 사본을 합격 폴더로 옮깁니다.`,
  /** 검사한 사진의 판정이 모두 같을 때의 첫 줄 */
  allSame: { OK: '검사한 사진이 모두 합격입니다', NG: '검사한 사진이 모두 불합격입니다' },
  allSameLead: (n: number) => `사진 ${num(n)}장을 모두 처리했고 재검으로 남은 사진이 없습니다.`,
  /** 영역을 키로 고르고 답한다 */
  regionKeys: 'N 다음 영역 · B 불량 확인 · U 해제',
  regionRows: [
    ['N', '다음 영역 표시'],
    ['B', '표시한 영역 불량 확인'],
    ['U', '표시한 영역 해제'],
  ] as readonly (readonly [string, string])[],
  regionSaving: '기록하는 중',
  book: '불량 정의 보기',
  bookClose: '불량 정의 닫기',
} as const;
