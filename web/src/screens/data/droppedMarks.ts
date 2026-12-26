import type { EarlyCause } from '../../messages.labeledit';

/** 받지 않은 표시 하나: 몇 번 사진에서, 무엇을 하는 동안, 박스인지 영역인지 */
export interface DroppedMark {
  photo: number;
  cause: EarlyCause;
  mark: 'box' | 'area';
}

/**
 * 문장의 때. fresh: 방금 바뀌어 아직 읽지 못했다. open: 확인을 누를 수 있다. leaving: 확인을 눌렀고, 둘째 누름을 받으려고
 * 잠시 자리를 지킨다.
 */
export interface Told {
  /** 사진마다 하나, 가장 나중에 버린 것이 끝에 있다 */
  drops: readonly DroppedMark[];
  phase: 'fresh' | 'open' | 'leaving';
  /** 문장이 바뀐 횟수. 바뀔 때마다 다시 눈에 띄고 다시 읽힌다. */
  turn: number;
}

/** 가장 나중 사진 말고 번호로 적는 앞선 사진의 수. 나머지는 장수로 적고, 확인을 누른 뒤에 적는다. */
export const EARLIER_SHOWN = 5;

export const NOTHING_TOLD: Told = { drops: [], phase: 'open', turn: 0 };

type Act =
  | { type: 'drop'; drop: DroppedMark }
  /** 같은 자리의 다른 문장이 새로 나왔다 */
  | { type: 'other' }
  | { type: 'press' }
  /** 문장이 바뀌거나 확인을 누른 뒤 정한 시간이 지났다 */
  | { type: 'time' };

/** 문장에 적는 것: 가장 나중 것, 번호로 적는 앞선 사진, 장수로만 적는 앞선 사진 */
export function sentenceOf(drops: readonly DroppedMark[]) {
  const newest = drops.at(-1);
  if (!newest) return null;
  const earlier = drops.slice(0, -1).map((d) => d.photo);
  const shown = earlier.slice(-EARLIER_SHOWN).sort((a, b) => a - b);
  return { newest, shown, more: earlier.length - shown.length };
}

/** 확인을 누른 문장에 번호가 있던 사진은 끝났고, 장수로만 적은 사진은 남는다. */
const unread = ({ drops, phase }: Told) =>
  phase === 'leaving' ? drops.slice(0, -(1 + EARLIER_SHOWN)) : drops;

export function told(state: Told, act: Act): Told {
  switch (act.type) {
    case 'drop':
      return {
        drops: [...unread(state).filter((d) => d.photo !== act.drop.photo), act.drop],
        phase: 'fresh',
        turn: state.turn + 1,
      };
    case 'other':
      return { drops: unread(state), phase: 'fresh', turn: state.turn + 1 };
    case 'press':
      // 읽을 수 있었던 문장만 확인한다.
      return state.phase === 'open' ? { ...state, phase: 'leaving' } : state;
    case 'time': {
      if (state.phase !== 'leaving') return { ...state, phase: 'open' };
      const drops = unread(state);
      return drops.length
        ? { drops, phase: 'fresh', turn: state.turn + 1 }
        : { ...state, drops, phase: 'open' };
    }
  }
}
