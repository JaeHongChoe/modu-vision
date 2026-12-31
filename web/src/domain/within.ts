/**
 * 결과를 모르는 요청 뒤에 다시 읽거나 다시 보낸 것을 기다리는 시간. 보통은 1초 안에 답이 오고, 사진이 많은 프로젝트에서
 * 여러 쪽을 읽어도 끝날 만큼 둔다. 이보다 길면 사람이 할 수 있는 일 없이 ‘저장 중’만 본다. 시간이 지나면 화면은 무엇을
 * 확인하지 못했는지 말하고 할 수 있는 일을 보인다.
 */
export const REREAD_LIMIT_MS = 8_000;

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
