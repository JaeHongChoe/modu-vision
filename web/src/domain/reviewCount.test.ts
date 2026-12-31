import { readdirSync, readFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { describe, expect, it } from 'vitest';
import { reviewNote, reviewShare, reviewsMost, reviewText } from './reviewCount';

describe('사람이 확인할 장수', () => {
  it('재검, 보류한 합격 후보, 전체를 저마다의 이름으로 말한다', () => {
    expect(reviewText({ review: 7, modelReview: 2, heldPasses: 5 })).toBe(
      '사람이 확인할 사진 7장(재검 2 + 보류한 합격 후보 5)',
    );
    expect(reviewText({ review: 7, modelReview: 2 })).toBe('사람이 확인할 사진 7장(재검 2)');
    expect(reviewText({ review: 7, recordedReview: 2 })).toBe('사람이 확인할 사진 7장(재검 2)');
    expect(reviewText({ review: 7, heldPasses: 5 })).toBe(
      '사람이 확인할 사진 7장(보류한 합격 후보 5)',
    );
    expect(reviewText({ review: 1, modelReview: 1, heldPasses: 0 })).toBe('재검 1장');
    expect(reviewText({ modelReview: 1001 })).toBe('재검 1,001장');
  });
  it('부분을 모르면 전체만 말하고, 더해서 전체가 되지 않는 부분은 말하지 않는다', () => {
    expect(reviewText({ review: 3 })).toBe('사람이 확인할 사진 3장');
    expect(reviewText({ review: 7, modelReview: 2, heldPasses: 4 })).toBe('사람이 확인할 사진 7장');
  });
  it('모르는 수는 0이 아니라 미측정이고 분모를 모르면 비율이 없다', () => {
    expect(reviewText({ review: null })).toBe('사람이 확인할 사진 미측정');
    for (const total of [null, undefined, 0]) {
      expect(reviewShare(3, total)).toBeNull();
      expect(reviewNote({ review: 3 }, total)).toBeNull();
      expect(reviewsMost({ review: 3 }, total)).toBe(false);
    }
    expect(reviewShare(null, 8)).toBeNull();
  });
  it('비율은 0~100 안이고 반올림으로 없음이나 전부가 되지 않는다', () => {
    expect(reviewShare(63, 66)).toBe(95);
    expect(reviewShare(0, 66)).toBe(0);
    expect(reviewShare(-9, 66)).toBe(0);
    expect(reviewShare(99, 66)).toBe(100);
    expect(reviewShare(1, 1000)).toBe('1% 미만');
    expect(reviewShare(999, 1000)).toBe('99% 초과');
    expect(reviewNote({ review: 63 }, 66)).toBe('전체의 95%');
    expect(reviewNote({ review: 7, modelReview: 2, heldPasses: 5 }, 8)).toBe(
      '재검 2 + 보류한 합격 후보 5',
    );
  });
});

const SRC = resolve(import.meta.dirname, '..');
const sources = (dir = ''): string[] =>
  readdirSync(join(SRC, dir), { withFileTypes: true }).flatMap((entry) => {
    const path = dir ? `${dir}/${entry.name}` : entry.name;
    if (entry.isDirectory()) return sources(path);
    return /\.tsx?$/.test(path) && !/\.(test|test-d)\.tsx?$/.test(path) ? [path] : [];
  });
const SENTENCE = /(?:재검|사람이 확인할 사진|보류한 합격 후보|전체의) \$\{/g;

/**
 * 평가 사진의 장수가 아닌 `재검 N장`: 검사에서 확인을 기다리는 사진, 판정 기준을 고르는 미리 보기, 하루 확인량 예상.
 * 평가 결과의 장수를 말하는 문구는 여기에 더하지 않고 reviewText를 쓴다.
 */
const OTHER_MEANING: Record<string, number> = {
  'assistant/fake.ts': 1,
  'messages.access.ts': 1,
  'messages.adminSetup.ts': 2,
  'messages.assistantLocal.ts': 1,
  'messages.counts.ts': 1,
  'messages.evalcharts.ts': 3,
  'messages.home.ts': 2,
  'messages.inspect.ts': 2,
  'messages.lineOriginals.ts': 1,
  'messages.operation.ts': 8,
  'messages.review.ts': 2,
  'messages.routing.ts': 2,
  'messages.sfRun.ts': 1,
  'messages.trends.ts': 2,
  'messages.ts': 6,
};
/** 나눈 장수를 나르거나 순서를 정하는 곳. 문장은 만들지 않는다. */
const CARRIES = [
  'api/generated.ts',
  'api/http/evaluationHttp.ts',
  'api/types.ts',
  'assistant/modelSummary.ts',
  'domain/comparisonOrder.ts',
];

describe('장수의 문장은 한 곳에서만 만든다 (V26, V27, V32)', () => {
  it('다른 파일이 재검, 보류, 전체, 비율의 문장을 스스로 만들지 않는다', () => {
    const found: Record<string, number> = {};
    for (const path of sources()) {
      if (path === 'domain/reviewCount.ts') continue;
      const count = readFileSync(join(SRC, path), 'utf8').match(SENTENCE)?.length ?? 0;
      if (count) found[path] = count;
    }
    expect(found).toEqual(OTHER_MEANING);
  });
  it('나눈 장수를 읽는 파일은 정해져 있다', () => {
    const readers = sources().filter(
      (path) =>
        path !== 'domain/reviewCount.ts' &&
        !CARRIES.includes(path) &&
        /\.(?:modelReview|heldPasses|recordedReview)\b/.test(readFileSync(join(SRC, path), 'utf8')),
    );
    expect(readers).toEqual([]);
  });
});
