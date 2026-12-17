/** 현장 불량 묶음의 순차 상한. 서버 sequential_gate.py와 같은 식이다. */
const missFactor = 0.4;

export function fieldUpper95(misses: number, defects: number): number | null {
  if (!defects) return null;
  if (misses === defects) return 1;
  const gain = (Math.log(20) - misses * Math.log(missFactor)) / (defects - misses);
  return -Math.expm1(-gain) / (1 - missFactor * Math.exp(-gain));
}

export function fieldNeeded(misses: number, defects: number, target: number): number {
  const gain = Math.log1p(((1 - missFactor) * target) / (1 - target));
  const catches = Math.ceil((Math.log(20) - misses * Math.log(missFactor)) / gain);
  return Math.max(0, catches - (defects - misses));
}
