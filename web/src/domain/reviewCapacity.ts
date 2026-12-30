/** 교대당 재검 한도 입력. 두 칸을 함께 채우거나 함께 비운다. 그 밖의 입력은 null(거절). */
export function capacityInput(
  hours: string,
  reviews: string,
): { shiftHours: number | null; reviewsPerShift: number | null } | null {
  const read = (text: string, maximum: number) => {
    const plain = text.trim();
    // 천 단위 구분 기호는 화면의 표기 그대로일 때만 받는다 ("1,2"를 12로 읽지 않는다).
    if (!/^(?:\d+|\d{1,3}(?:,\d{3})+)$/.test(plain)) return null;
    const value = Number(plain.replaceAll(',', ''));
    return value >= 1 && value <= maximum ? value : null;
  };
  if (!hours.trim() && !reviews.trim()) return { shiftHours: null, reviewsPerShift: null };
  const shiftHours = read(hours, 24);
  const reviewsPerShift = read(reviews, 1_000_000);
  return shiftHours && reviewsPerShift ? { shiftHours, reviewsPerShift } : null;
}
