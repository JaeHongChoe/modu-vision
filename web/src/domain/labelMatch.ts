import type { LabelPreview } from '../api';

export type MatchLevel = 'none' | 'few' | 'ok';

/**
 * 다른 도구의 이름표를 가져올 때 사진과 이름표의 짝이 얼마나 맞았는지.
 * 없음은 가져오기 전에 크게 알리고, 절반 미만이면 경고한다. 서버가 수를 주지 않으면(이전 서버) 판단하지 않는다.
 */
export function matchLevel(
  preview: Pick<LabelPreview, 'photos' | 'matchedPhotos' | 'eligiblePhotos' | 'eligibleMatches'>,
): MatchLevel {
  const photos = preview.eligiblePhotos ?? preview.photos;
  const matched = preview.eligibleMatches ?? preview.matchedPhotos;
  if (matched === undefined || matched === null || photos === 0) return 'ok';
  if (matched === 0) return 'none';
  return matched * 2 < photos ? 'few' : 'ok';
}
