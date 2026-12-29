import type { UnseenPreview, UnseenResult } from '../api/generated';
import type { ModelListItem } from '../api/training';
import { modelNumber } from './modelNames';
import { usableModel } from './training';

/** 운영 모델이 없으면 비교 대상이 하나로 정해질 때만 제안한다. */
export function onlyPeer(items: ModelListItem[] | undefined, id?: string | null) {
  const peers = items?.filter((item) => item.id !== id && usableModel(item));
  return peers?.length === 1 ? peers[0]!.id : null;
}

export function conclusion(
  models: string[],
  result: UnseenResult,
  { good, defects, minimum }: Pick<UnseenPreview, 'good' | 'defects' | 'minimum'>,
) {
  if (good < minimum || defects < minimum)
    return `양품과 불량이 각각 ${minimum}장 이상이어야 판단할 수 있습니다.`;
  const a = result.counts[models[0]!]!;
  const b = result.counts[models[1]!]!;
  const photos = a.missed - b.missed;
  const places = (a.missedPlaces ?? 0) - (b.missedPlaces ?? 0);
  if (photos * places < 0)
    return '놓친 사진이 더 적은 모델과 놓친 위치가 더 적은 모델이 달라 우열을 판단할 수 없습니다.';
  if (!photos && !places) return '놓친 수가 같아 어느 모델이 더 나은지 판단할 수 없습니다.';
  const winner = models[(photos || places) < 0 ? 0 : 1]!;
  const delta = [
    photos && `불량 사진 ${Math.abs(photos)}장`,
    places && `불량 위치 ${Math.abs(places)}곳`,
  ].filter(Boolean);
  return `모델 번호 ${modelNumber(winner)}에서 놓친 수가 더 적습니다 · ${delta.join(', ')} 차이`;
}
