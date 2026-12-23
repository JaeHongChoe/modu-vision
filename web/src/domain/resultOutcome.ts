import type { ValidationFacts } from '../api/generated';
import type { ResultOutcome, Results } from '../api/types';
import { result as M, server as S } from '../messages';
import { classReview } from '../messages.routing';

/** 이보다 적은 사진으로 잰 결과는 장수로만 적는다. */
export const FEW_PHOTOS = 20;

/**
 * 정답 비율의 글. 모델을 고르는 데 쓴 사진이거나 사진이 적으면 null이며, 이때 어느 칸에도 비율을 적지 않는다.
 * 틀린 사진이 있는데 100%로, 맞힌 사진이 있는데 0%로 반올림하지 않는다.
 */
export function accuracyText(e: {
  correct: number;
  total: number;
  usedForSelection: boolean;
}): string | null {
  if (e.usedForSelection || e.total < FEW_PHOTOS) return null;
  const rounded = Math.round((e.correct / e.total) * 100);
  if (rounded === 100 && e.correct < e.total) return '99% 초과';
  if (rounded === 0 && e.correct > 0) return '1% 미만';
  return `${rounded}%`;
}

/** 서버가 센 놓친 불량과 과검출. 다른 묶음의 수이거나 서로 맞지 않으면 쓰지 않는다. */
export function outcomeOf(
  split: 'val' | 'test',
  total: number,
  facts: ValidationFacts | null | undefined,
): ResultOutcome | undefined {
  if (!facts || (facts.split && facts.split !== split)) return undefined;
  const goods = (facts.total ?? total) - facts.defects;
  if (goods < 0 || facts.missed > facts.defects) return undefined;
  const overcalls = facts.overcalls ?? null;
  return {
    defects: facts.defects,
    missed: facts.missed,
    errors: facts.misclassifiedDefects ?? null,
    goods,
    overcalls: overcalls !== null && overcalls <= goods ? overcalls : null,
  };
}

/** 제목: 놓친 불량이 먼저, 과검출이 다음이다. 비교한 불량이 없으면 놓친 불량을 0장이라고 하지 않는다. */
export function outcomeHeadline(word: string, o: ResultOutcome): string {
  const over =
    o.goods > 0 && o.overcalls !== null ? M.outcome.overcalls(o.goods, o.overcalls) : null;
  if (o.defects === 0) return [M.outcome.noDefects(word), over].filter(Boolean).join(' · ');
  return [
    M.outcome.missed(word, o.defects, o.missed),
    // 오분류했지만 재검으로 보낸 불량도 제목에서 빠지지 않는다.
    o.errors !== null && o.errors > o.missed ? classReview.count(o.errors) : null,
    over,
  ]
    .filter(Boolean)
    .join(' · ');
}

/** 자세한 숫자의 앞부분. 비율은 accuracyText가 허락할 때만 있다. */
export function resultMetrics(
  word: string,
  e: { correct: number; total: number },
  accuracy: string | null,
  o: ResultOutcome | undefined,
): Results['metrics'] {
  return [
    ...(o
      ? [
          {
            value: o.defects > 0 ? `${o.missed} / ${o.defects}` : M.outcome.unmeasured,
            description: M.outcome.missedCaption,
            term: M.outcome.missedTerm,
          },
          {
            value:
              o.goods > 0 && o.overcalls !== null
                ? `${o.overcalls} / ${o.goods}`
                : M.outcome.unmeasured,
            description: M.outcome.overcallCaption,
            term: M.outcome.overcallTerm,
          },
        ]
      : []),
    {
      value: `${e.correct} / ${e.total}`,
      description: S.metricCorrectDesc,
      term: S.metricCorrectTerm,
    },
    ...(accuracy !== null
      ? [{ value: accuracy, description: S.metricAccuracy(word), term: S.metricAccuracyTerm }]
      : []),
  ];
}
