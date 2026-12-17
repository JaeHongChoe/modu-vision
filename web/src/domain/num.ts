/** 화면의 수 표기: 장·개·건 앞의 수는 천 단위 구분 기호를 쓴다 (5000장 → 5,000장). 글은 그대로 둔다. */
export function num(v: number | string | null | undefined): string {
  return typeof v === 'number' ? v.toLocaleString('ko-KR') : String(v ?? '');
}

/** 사진 번호는 화면의 천 단위 구분 기호를 그대로 입력할 수도 있습니다. */
export function photoNumber(text: string, total: number): number | null {
  const s = text.trim();
  if (!/^(?:\d+|\d{1,3}(?:,\d{3})+)$/.test(s)) return null;
  const n = Number(s.replaceAll(',', ''));
  return Number.isSafeInteger(n) && n >= 1 && n <= total ? n : null;
}

/** 분류 판정에 쓰는 서버의 소수 넷째 자리까지 보존한다 (0.9986 → 99.86). */
export function confidencePercent(v: number): number {
  return Math.round(v * 10000) / 100;
}
