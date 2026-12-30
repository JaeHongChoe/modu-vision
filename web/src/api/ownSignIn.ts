export function csrfHeaders(): Record<string, string> {
  if (typeof document === 'undefined') return {};
  const value = document.cookie
    .split('; ')
    .find((v) => v.startsWith('__Host-mv-csrf='))
    ?.split('=')[1];
  return value ? { 'X-CSRF-Token': value } : {};
}

/** 다른 사람이 로그인한 것을 요청을 보내려다 알았을 때 창에 보내는 사건 */
export const OTHER_PERSON = 'mv-other-person';

export const signInToken = (): string | undefined => csrfHeaders()['X-CSRF-Token'];

/**
 * 이 문서의 사람과 이 브라우저에 지금 로그인한 사람이 같은지 요청을 보내기 직전에 확인한다.
 * 로그인 쿠키는 모든 탭이 함께 쓴다. 다른 탭에서 다른 사람이 로그인하면 이 탭에 남은 요청은 그 사람의 이름으로 나간다.
 * 로그인할 때마다 바뀌고 화면에서 읽을 수 있는 요청 확인 쿠키(CSRF)로 바뀐 것을 알고, 바뀌었을 때만 누구인지 서버에 묻는다.
 */
function guard() {
  let own: { person: string; token: string | undefined } | null = null;
  let closed = false;
  let asking: Promise<boolean> | null = null;

  /** 서버가 이 사람의 로그인이라고 답했다. token은 그 요청을 보낼 때의 값이다. */
  function holdSignIn(person: string, token = signInToken()) {
    if (!closed) own = { person, token };
  }

  /** 이 문서의 사람이 아닌 사람이 로그인했다. 문서가 사라질 때까지 이 문서의 요청을 더 보내지 않는다. */
  function closeSignIn() {
    closed = true;
  }

  /**
   * 묻지 않고도 이 문서의 로그인임을 아는가. owner를 주면 그 계정의 것인지도 본다.
   * 쿠키가 없으면 아무도 로그인하지 않은 것이므로 그대로 보내 서버의 만료 답을 받는다. 로그인 없는 설치는 언제나 참이다.
   */
  function signInIsOwn(owner?: string): boolean {
    if (closed || (owner !== undefined && own?.person !== owner)) return false;
    const token = signInToken();
    return own === null || token === undefined || token === own.token;
  }

  async function ask(): Promise<boolean> {
    const token = signInToken();
    let response: Response;
    try {
      response = await fetch('/api/session/me');
    } catch {
      return false;
    }
    // 끝난 로그인은 요청의 답으로 알리게 둔다 (로그인 화면과 저장되지 않은 작업의 안내).
    if (response.status === 401) return !closed;
    const answer = response.ok ? await response.json().catch(() => null) : null;
    const person = typeof answer?.id === 'string' ? answer.id : undefined;
    if (closed || token !== signInToken() || person === undefined) return false;
    if (person !== own?.person) {
      window.dispatchEvent(new Event(OTHER_PERSON));
      return false;
    }
    holdSignIn(person, token);
    return true;
  }

  /** 이 문서의(owner를 주면 그 계정의) 로그인인지 확인한다. 확인하지 못하면 거짓이다. */
  async function ownSignIn(owner?: string): Promise<boolean> {
    if (signInIsOwn(owner)) return true;
    if (closed || (owner !== undefined && own?.person !== owner)) return false;
    asking ??= ask().finally(() => {
      asking = null;
    });
    return asking;
  }

  /** 다른 사람의 로그인으로는 보내지 않는 fetch. 보내지 않은 요청은 연결되지 않은 요청처럼 실패한다. */
  const ownFetch: typeof fetch = async (...args) => {
    if (!signInIsOwn()) {
      const token = signInToken();
      if (!(await ownSignIn()) || closed || token !== signInToken())
        throw new TypeError('signed in as another person');
    }
    return fetch(...args);
  };

  return { holdSignIn, closeSignIn, signInIsOwn, ownSignIn, ownFetch };
}

const current = guard();
export const { holdSignIn, signInIsOwn, ownSignIn, ownFetch } = current;
let first: ReturnType<typeof guard> | undefined;

// 앞사람의 문서는 계속 닫아 둔다. 다음 사람이 바로 임시 비밀번호를 바꾸는 동안에는
// 그 사람의 로그인으로 비밀번호 변경과 로그아웃만 확인한다.
export function closeSignIn(firstPerson?: string) {
  current.closeSignIn();
  first?.closeSignIn();
  first = firstPerson ? guard() : undefined;
  if (firstPerson) first?.holdSignIn(firstPerson);
}

export function accountFetch(path: string): typeof fetch {
  return first && (path === 'password' || path === 'logout') ? first.ownFetch : ownFetch;
}
