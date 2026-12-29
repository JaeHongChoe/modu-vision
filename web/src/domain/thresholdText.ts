/**
 * 판정 기준값을 백분율 글로 쓴다. 기준은 반올림으로 뜻이 바뀌면 안 된다.
 * 1보다 작은 기준을 "100%"로, 0보다 큰 기준을 "0%"로 쓰지 않는다.
 * 소수 둘째 자리까지 쓰고, 그래도 100%나 0%가 되면 자릿수를 늘린다 (0.9976 → 99.76%, 0.99999 → 99.999%).
 */
export function thresholdPercent(v: number): string {
  const pct = v * 100;
  for (let digits = 2; digits <= 6; digits++) {
    const text = trim(pct.toFixed(digits));
    const shown = Number(text);
    if ((v < 1 && shown >= 100) || (v > 0 && shown <= 0)) continue;
    return `${text}%`;
  }
  return exactThresholdPercent(v);
}

/** 동등성 확인과 끝값에 가까운 기준은 원래 정밀도를 백분율 한 가지로 보인다. */
const precisePercent = new Intl.NumberFormat('ko-KR', {
  style: 'percent',
  useGrouping: false,
  maximumSignificantDigits: 17,
});
export const exactThresholdPercent = (value: number) => precisePercent.format(value);

/** 저장된 기준을 옮길 때는 경계의 값이 바뀌지 않도록 모든 유효한 자릿수를 유지한다. */
export function exactThreshold(value: number, digits: number) {
  const text = value.toFixed(digits);
  return Number(text) === value ? text : String(value);
}

/** 사진별 점수는 잘린 끝값도 확정적인 0%나 100%로 읽히지 않게 한다. */
export function scorePercentText(value: number): string {
  if (!Number.isFinite(value) || value < 0 || value > 1) return '—';
  if (value > 0 && value < 0.0001) return '0.01% 미만';
  if (value < 1 && value > 0.9999) return '99.99% 초과';
  return thresholdPercent(value);
}

const trim = (s: string) => (s.includes('.') ? s.replace(/\.?0+$/, '') : s);

/** 조건을 만족한다고 쓴 범위를 넓히지 않는다. 뺄셈 오차를 먼저 버린다. */
export function ruleLimit(
  value: number,
  relation: '이상' | '초과' | '미만' | '이하',
  percent = false,
) {
  value = Math.round(value * 1_000_000_000) / 1_000_000_000;
  const scale = percent ? 1_000_000 : 10_000;
  const nearest = Math.round(value * scale);
  const upper = relation === '이상' || relation === '초과';
  const delta = upper ? Number(nearest / scale < value) : -Number(nearest / scale > value);
  return (nearest + delta) / 10_000;
}
