/** 발급할 때 보여 준 공개 번호의 앞 여덟 글자. 같은 번호로 보일 때만 전체를 표시한다. */
export function lineKeyNumbers(keys: readonly { id: string }[]) {
  const prefixes = new Map<string, number>();
  for (const { id } of keys) {
    const short = id.slice(0, 8);
    prefixes.set(short, (prefixes.get(short) ?? 0) + 1);
  }
  return (id: string) => {
    const short = id.slice(0, 8);
    return prefixes.get(short) === 1 ? short : id;
  };
}
