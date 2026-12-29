/**
 * 결과 화면 첫 카드의 말. 수와 문장은 서버의 ModelUse에서 오며 여기서 새로 세지 않는다.
 * 큰 글자는 놓친 불량 하나이고, 서버 문장에서 같은 수를 되풀이하는 부분만 뺀다.
 */
import type { ModelUse } from '../api/generated';
import { result2 } from '../messages.result2';

const D = result2.decision;

export interface UseStatement {
  headline: string;
  /** 큰 글자가 말하지 않은 나머지 */
  rest: string;
  tone: 'ok' | 'warn' | 'bad';
}

const TONE = { usable: 'ok', misses: 'warn', too_few: 'warn', not_usable: 'bad' } as const;

export function statementOf(use: ModelUse): UseStatement {
  const { defects, missed, sentence, noPassLine } = use;
  const tone = TONE[use.code];
  const without = (...parts: string[]) =>
    parts
      .reduce((text, part) => text.replace(part, ''), sentence)
      .replace(/\s+/g, ' ')
      .trim();
  if (use.code === 'too_few') {
    const few = use.name === '사진 부족';
    return { headline: few ? D.tooFew : D.unknown, rest: without('판단할 수 없습니다.'), tone };
  }
  if (use.code === 'not_usable' && !missed)
    return { headline: `${D.verdict.improve}.`, rest: without(`${D.verdict.improve}.`), tone };
  const headline = D.missed(defects, missed ?? 0, '장', noPassLine);
  return {
    headline,
    rest: without(
      headline,
      D.missed(null, missed ?? 0, '장', noPassLine),
      '현재 기준으로 평가에서 놓친 불량이 없습니다.',
      '평가에서 불량을 양품으로 본 사진이 없습니다.',
    ),
    tone,
  };
}

/** 카드의 채운 단추: 서버가 행동 문장과 함께 고른 걸음. 걸음이 없는 이전 답은 판단으로 고른다. */
export type UseStep =
  | { kind: 'photos'; label: string }
  | { kind: 'settings' | 'advanced' | 'install' | 'misses' | 'inspect' };

export function stepOf(use: ModelUse): UseStep {
  const { step, short = [], shortLabel, code } = use;
  if (code === 'usable' && !use.wrongClasses.length) return { kind: 'inspect' };
  if (step === 'photos')
    return {
      kind: 'photos',
      label: shortLabel
        ? D.addLabel(shortLabel)
        : short.length === 1
          ? D.addClass[short[0]!]
          : D.addPhotos,
    };
  if (step === 'settings' || step === 'advanced' || step === 'install' || step === 'misses')
    return { kind: step };
  if (step) return { kind: 'inspect' };
  if (code === 'not_usable' || use.wrongClasses.length) return { kind: 'advanced' };
  return { kind: code === 'misses' ? 'misses' : 'inspect' };
}
