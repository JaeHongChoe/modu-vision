import type { CandidateValidation, ComparedCall, ComparedPhoto } from '../training';
import { photoDataUrl } from './photoArt';

/**
 * 가짜 비교의 사진별 판정. 모델마다 놓친 불량·과검출·재검 수가 표와 같게 나오도록
 * 같은 사진 목록 위에서 모델 번호로 자리를 비켜 고른다.
 */
const DEFECTS = 22;

export function comparedPhotos(total: number): ComparedPhoto[] {
  return Array.from({ length: total }, (_, i) => {
    const defective = i < DEFECTS;
    const url = photoDataUrl(
      defective
        ? { kind: 'bolt', defect: i % 2 ? 'scratch' : 'rust', seed: 400 + i }
        : { kind: 'bolt', seed: 400 + i },
    );
    return {
      id: `cmp-${i + 1}`,
      name: `compare-${String(i + 1).padStart(3, '0')}.jpg`,
      defective,
      truth: defective ? [i % 2 ? '긁힘' : '녹'] : ['양품'],
      width: 200,
      height: 200,
      thumbnailUrl: url,
      previewUrl: url,
    };
  });
}

export function comparedCalls(
  photos: readonly ComparedPhoto[],
  row: CandidateValidation,
  offset: number,
): ComparedCall[] {
  const defects = photos.filter((p) => p.defective);
  const goods = photos.filter((p) => !p.defective);
  const pick = (list: readonly ComparedPhoto[], n: number, shift: number) =>
    new Set(
      Array.from(
        { length: Math.min(n, list.length) },
        (_, k) => list[(k + shift) % list.length]!.id,
      ),
    );
  const missed = pick(defects, row.missed ?? 0, offset * 2);
  const over = pick(goods, row.falseRejects ?? 0, offset * 3);
  const rest = goods.filter((p) => !over.has(p.id));
  const review = pick(rest, row.review, offset * 5);
  return photos.map((p, i) => {
    const verdict =
      missed.has(p.id) || (!p.defective && !over.has(p.id) && !review.has(p.id))
        ? 'OK'
        : review.has(p.id)
          ? 'REVIEW'
          : 'NG';
    const score = 0.55 + (((i + 1) * (offset + 3)) % 40) / 100;
    const boxes =
      verdict === 'NG'
        ? [
            {
              x: 40 + offset * 12,
              y: 60,
              w: 50,
              h: 36,
              cls: p.truth[0] ?? '불량',
              confidence: score,
            },
          ]
        : [];
    return { photoId: p.id, verdict, modelVerdict: verdict, score, boxes };
  });
}
