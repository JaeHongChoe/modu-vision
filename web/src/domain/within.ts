/**
 * 답을 ms까지만 기다린다. 그때까지 답이 없으면 undefined를 돌려주고, 거절된 답은 그대로 던진다.
 * 요청을 멈추지는 않는다. 늦게 온 답을 스스로 다루도록 work에 기다림이 끝났는지 묻는 함수를 준다.
 */
export async function within<T>(
  ms: number,
  work: (late: () => boolean) => Promise<T>,
): Promise<T | undefined> {
  let over = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  const limit = new Promise<undefined>((resolve) => {
    timer = setTimeout(() => {
      over = true;
      resolve(undefined);
    }, ms);
  });
  try {
    return await Promise.race([work(() => over), limit]);
  } finally {
    clearTimeout(timer);
  }
}
