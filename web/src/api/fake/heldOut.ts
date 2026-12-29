import type { HeldOutOutlook, SplitNumbers } from '../generated';
import { testDefectsMissing } from './routingForecast';

const MINIMUM = 30;

/**
 * 가짜 어댑터의 시험 불량 수. 서버(backend/api/v2/splits.py의 held_out_outlook)와 같은 모양이고,
 * 묶음 없이 비율대로만 센다. 이상 영역의 기본 분할은 불량을 검증과 시험에 반씩 둔다.
 */
export function fakeHeldOut(
  photos: number,
  defects: number,
  anomaly = false,
  chosen?: number[],
  fixed = false,
): HeldOutOutlook {
  const numbers = (ratios: number[], half = false): SplitNumbers => {
    const [train = 0, validation = 0, test = 0] = ratios;
    const held = anomaly ? validation + test : 1;
    const testDefects = Math.floor(defects * (half ? 0.5 : test / held));
    const validationDefects = anomaly
      ? defects - testDefects
      : Math.round((defects - testDefects) * (validation / (train + validation)));
    const trainDefects = defects - testDefects - validationDefects;
    return {
      ratios,
      trainPhotos: Math.round((photos - defects) * train) + trainDefects,
      trainDefects,
      validationDefects,
      testDefects,
    };
  };
  const now = chosen
    ? numbers(chosen)
    : photos >= 30
      ? numbers([0.7, 0.15, 0.15], anomaly)
      : numbers([0.75, 0.25, 0], anomaly);
  if (fixed)
    return {
      defects,
      minimum: MINIMUM,
      changeable: false,
      now,
      notice: now.testDefects < MINIMUM ? testDefectsMissing(now.testDefects) : null,
    };
  const validation = Math.round((now.ratios[1] ?? 0) * 100);
  let enough: SplitNumbers | null = null;
  for (
    let test = 1;
    now.testDefects < MINIMUM && !enough && test <= (100 - validation) / 2;
    test++
  ) {
    const next = numbers([(100 - validation - test) / 100, validation / 100, test / 100]);
    if (
      next.testDefects >= MINIMUM &&
      next.validationDefects > 0 &&
      (anomaly || next.trainDefects > 0)
    )
      enough = next;
  }
  const [, held = 0, test = 0] = chosen ?? [0.7, 0.15, 0.15];
  const share = anomaly ? (chosen ? test / (held + test || 1) : 0.5) : test;
  const need = share ? Math.ceil(Number((MINIMUM / share).toFixed(6))) : null;
  return { defects, minimum: MINIMUM, need, changeable: true, now, enough };
}
