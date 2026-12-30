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
  const work = workload(models, result);
  if (photos * places < 0)
    return `놓친 사진이 더 적은 모델과 놓친 위치가 더 적은 모델이 달라 우열을 판단할 수 없습니다.${work}`;
  if (!photos && !places)
    return `놓친 불량은 두 모델이 불량 ${defects}장 중 ${a.missed}장으로 같습니다.${work}`;
  const winner = models[(photos || places) < 0 ? 0 : 1]!;
  const delta = [
    photos && `불량 사진 ${Math.abs(photos)}장`,
    places && `불량 위치 ${Math.abs(places)}곳`,
  ].filter(Boolean);
  return `모델 번호 ${modelNumber(winner)}에서 놓친 수가 더 적습니다 · ${delta.join(', ')} 차이.${work}`;
}

/** 두 모델이 사람에게 맡기는 양. 서버의 예상값을 그대로 적고, 어느 한쪽이라도 재지 않았으면 말하지 않는다. */
function workload(models: string[], result: UnseenResult) {
  const [a, b] = models.map((id) => result.counts[id]!.toPerson);
  if (a == null || b == null) return '';
  if (a === b) return ` 사람이 확인할 사진도 ${a}장으로 같습니다.`;
  const less = a < b ? 0 : 1;
  return ` 사람이 확인할 사진은 모델 번호 ${modelNumber(models[less]!)}에서 더 적습니다(${Math.min(a, b)}장, 다른 모델 ${Math.max(a, b)}장).`;
}
