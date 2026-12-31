import { readFileSync } from 'node:fs';
import { expect, it } from 'vitest';
import { reviewText, reviewWords } from './reviewCount';

// 화면과 서버의 이름을 한 파일에 대어 본다. 서버 쪽은 backend/tests/test_review_names_2026_12_31.py가 같은 파일을 읽는다 (V38).
interface Shared {
  names: Record<string, string>;
  cases: { review: number | null; own: number | null; held: number | null; says: string }[];
}
const shared = JSON.parse(
  readFileSync('../backend/tests/fixtures/review_count_names.json', 'utf8'),
) as Shared;

it('화면의 세 이름은 서버의 세 이름과 같다', () => {
  expect(reviewWords).toEqual(shared.names);
  const server = readFileSync('../backend/api/v2/review_counts.py', 'utf8');
  const named = /^NAMES = dict\((.*)\)$/m.exec(server)![1]!;
  expect(
    Object.fromEntries([...named.matchAll(/(\w+)="([^"]+)"/g)].map(([, key, word]) => [key, word])),
  ).toEqual(reviewWords);
});

it.each(shared.cases)('같은 수를 같은 구절로 말한다: $says', ({ review, own, held, says }) => {
  expect(reviewText({ review, modelReview: own, heldPasses: held })).toBe(says);
});
