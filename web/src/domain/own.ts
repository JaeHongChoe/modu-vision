/** 외부에서 받은 이름은 객체가 물려받은 속성과 같을 수 있다. */
export function own<T>(
  map: Readonly<Record<string, T>> | undefined | null,
  key: string,
): T | undefined {
  return map && Object.hasOwn(map, key) ? map[key] : undefined;
}
