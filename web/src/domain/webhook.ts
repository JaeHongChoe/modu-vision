/** 확인 창이나 거절 안내에 인증 정보가 든 주소를 반복하지 않는다. */
export function receiverAddress(value: unknown): string | null {
  if (typeof value !== 'string' || !/^https:\/\//i.test(value) || /\s|\\/.test(value)) return null;
  try {
    const url = new URL(value);
    if (!url.username && !url.password && url.hostname && !/^https:\/\/[^/?#]*@/i.test(value))
      return value;
  } catch {
    return null;
  }
  return null;
}
