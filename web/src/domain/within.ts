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

/**
 * `within`과 같되, work가 heard를 부를 때마다 처음부터 다시 센다. 보낸 바이트가 나아가거나 서버가 진행 중이라고 답하는 동안은
 * 답이 없는 것이 아니다. work는 기다림이 끝났으면(late) 새 요청을 보내지 않아야 한다.
 */
export async function whileHeard<T>(
  ms: number,
  work: (heard: () => void, late: () => boolean) => Promise<T>,
): Promise<T | undefined> {
  let over = false;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let end!: () => void;
  const limit = new Promise<undefined>((resolve) => {
    end = () => {
      over = true;
      resolve(undefined);
    };
  });
  const heard = () => {
    if (over) return;
    clearTimeout(timer);
    timer = setTimeout(end, ms);
  };
  heard();
  try {
    return await Promise.race([work(heard, () => over), limit]);
  } finally {
    over = true;
    clearTimeout(timer);
  }
}
