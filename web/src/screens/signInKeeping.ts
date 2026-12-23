/**
 * 한 PC를 여러 사람이 이어 쓸 때, 앞사람의 화면을 다음 사람에게 넘기지 않기 위한 기록.
 * - 이 탭의 방문 기록(뒤로 가기)은 브라우저가 지우게 해 주지 않는다. 그래서 화면을 연 로그인의 표시를 기록마다
 *   남기고, 다른 로그인의 표시가 있는 기록으로 돌아가면 그 화면 대신 오늘을 연다.
 * - 이 브라우저에 사람 구분 없이 남던 보기 기록(DROPPED)은 다른 사람이 로그인하면 지운다.
 * 저장하는 값은 계정의 내부 번호와 임의의 표시뿐이다. 이름, 비밀번호와 화면 내용은 남기지 않는다.
 */

/** 이 탭에서 마지막으로 로그인한 계정과 그 로그인의 표시 (sessionStorage). 로그아웃하면 person이 null이다. */
const TAB = 'mv-signin';
/** 이 브라우저에서 마지막으로 로그인한 계정 (localStorage) */
const BROWSER = 'mv-signin-person';
/** 사람의 보기 기록인데 계정 번호 없이 저장되는 것: 마지막으로 본 도우미 실행, 닫은 현장 알림 */
const DROPPED = [/^mv-assistant-run:/, /^mv-field-notice-dismissed$/];

interface Kept {
  person: string | null;
  mark: string;
}
export interface SignedIn {
  person: string;
  mark: string;
  /** 이 탭에서 다른 사람이 로그인했거나 로그아웃한 뒤다. 열려 있던 주소 대신 오늘을 연다. */
  home: boolean;
}

/** 이 문서의 로그인. 저장소를 쓸 수 없는 브라우저에서도 문서가 살아 있는 동안은 구분한다. */
let here: SignedIn | undefined;

function readTab(): Kept | null {
  try {
    const v = JSON.parse(sessionStorage.getItem(TAB) ?? 'null') as Partial<Kept> | null;
    return v && typeof v.mark === 'string' ? { person: v.person ?? null, mark: v.mark } : null;
  } catch {
    return null;
  }
}

function writeTab(value: Kept) {
  try {
    sessionStorage.setItem(TAB, JSON.stringify(value));
  } catch {
    /* 저장소를 못 쓰면 이 문서 안에서만 구분한다 */
  }
}

const newMark = () =>
  Array.from(crypto.getRandomValues(new Uint8Array(8)), (b) =>
    b.toString(16).padStart(2, '0'),
  ).join('');

function dropView(person: string) {
  try {
    if (localStorage.getItem(BROWSER) === person) return;
    for (const key of Object.keys(localStorage))
      if (DROPPED.some((pattern) => pattern.test(key))) localStorage.removeItem(key);
    localStorage.setItem(BROWSER, person);
  } catch {
    /* 저장소를 못 쓰면 남은 것도 없다 */
  }
}

/** 이 사람의 화면을 그리기 직전에 부른다. 같은 로그인으로 여러 번 불러도 결과가 같다. */
export function enter(person: string): SignedIn {
  if (here?.person === person) return here;
  const before = readTab();
  const same = before?.person === person;
  here = {
    person,
    mark: same ? before.mark : newMark(),
    home: (before !== null || here !== undefined) && !same,
  };
  writeTab({ person, mark: here.mark });
  dropView(person);
  return here;
}

/** 오늘을 열었다. 이 뒤에 여는 주소는 이 사람의 것이다. */
export function arrived() {
  if (here) here.home = false;
}

/** 로그아웃을 서버가 확인했다. 같은 사람이 다시 로그인해도 오늘에서 시작한다. */
export function leave() {
  here = undefined;
  writeTab({ person: null, mark: '' });
}

type EntryState = { key?: string; signIn?: string } | null;
const entry = () => window.history.state as EntryState;
// 이동을 막는 동안에는 주소창의 기록과 화면의 주소가 잠시 다르다. 화면에 보이는 기록일 때만 읽고 쓴다.
const shown = (key: string) => (entry()?.key ?? 'default') === key;

/** 지금 보이는 방문 기록을 다른 로그인에서 열었는가. 표시가 없으면(직접 연 주소) 아니다. */
export function foreignEntry(key: string, mark: string): boolean {
  const signIn = shown(key) ? entry()?.signIn : undefined;
  return signIn !== undefined && signIn !== mark;
}

export function markEntry(key: string, mark: string) {
  if (shown(key) && entry()?.signIn !== mark)
    window.history.replaceState({ ...window.history.state, signIn: mark }, '');
}

/** 앞사람의 문서를 버리고 오늘을 새로 연다. 메모리에 쥔 답과 입력은 문서와 함께 사라진다. */
export function openToday() {
  window.location.replace('/');
}

let channel: BroadcastChannel | null | undefined;
function tabs(): BroadcastChannel | null {
  if (channel === undefined)
    channel = typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel(TAB);
  return channel;
}

/** 같은 브라우저의 다른 탭에 로그인이 바뀌었다고 알린다. 받은 탭은 누구인지 서버에 묻는다. */
export function tellOtherTabs() {
  tabs()?.postMessage('changed');
}

export function onOtherTab(listener: () => void): () => void {
  const source = tabs();
  source?.addEventListener('message', listener);
  return () => source?.removeEventListener('message', listener);
}
