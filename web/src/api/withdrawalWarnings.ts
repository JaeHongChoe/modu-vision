import { place, WithdrawalBook, type Warned } from '../domain/withdrawal';
import type { PassCopyIssues } from './generated';
import type { Api } from './types';

/**
 * 합격 취소의 경고를 실을 수 있는 모든 답이 지나는 한 곳. 화면마다 답을 살피지 않으므로 어느 화면에서 보내거나 읽어도
 * 빠지지 않는다. 무엇을 남기고 거두는지는 domain/withdrawal.ts가 정한다.
 */
type Answer = Warned & {
  items?: (Warned & { id: number })[];
  stopped?: unknown;
  ledgerLoss?: unknown;
  passCopyIssues?: PassCopyIssues | null;
};
type Source = {
  /** Api 안의 묶음. 없으면 Api 자체 */
  part?: 'site' | 'projectAccess' | 'field';
  method: string;
} & (
  | { act: (project: string, ...rest: never[]) => string }
  | {
      read: (answer: Answer, project: string, ...rest: never[]) => [string, Warned][];
      /** 경고가 없다는 답을 믿을 수 있는가 */
      known?: (answer: Answer) => boolean;
      /** 답이 번호로 말한 사진의 경고. 답에 실린 목록은 일부일 수 있다. */
      named?: (answer: Answer, project: string) => [string, Warned][];
      /** 사본의 목록을 끝까지 실은 답이면 거기에 적힌 사진. 아니면 null */
      listed?: (answer: Answer, project: string) => string[] | null;
      /** 합격 폴더에 남은 사본의 수와, 답의 수와 목록이 서로 맞는가 */
      copies?: (answer: Answer, project: string) => { count: number; clear: boolean };
    }
);

const onPhoto = (project: string, run: string, photo: number) => place.photo(project, run, photo);
const onRun = (project: string, run: string) => place.run(project, run);
const onDrift = (project: string) => place.drift(project);
const onLine = (project: string, decision: string) => place.line(project, decision);

type Copy = PassCopyIssues['items'][number];
/** 합격 폴더에 넣으려던 사본인데 넣었는지 확인되지 않았다. 옮길 곳이 없으므로 합격이 취소된 사본이 아니다. */
const planned = (copy: Copy) => copy.state === 'waiting' && copy.place === '합격' && !copy.target;

/** 합격이 아니게 되었는데 사본이 아직 합격 폴더에 있는 사진 (서버의 inPassFolder와 같은 조건) */
const inPassFolder = (answer: Answer, project: string): [string, Warned][] =>
  (answer.passCopyWarning ? (answer.passCopyIssues?.items ?? []) : [])
    .filter(
      (copy) =>
        copy.state === 'waiting' &&
        copy.place === '합격' &&
        !planned(copy) &&
        copy.target !== '합격' &&
        !copy.folderChanged,
    )
    .map((copy) => [
      place.photo(project, copy.run, copy.photoId),
      { passCopyWarning: answer.passCopyWarning },
    ]);

const STATES = [
  'missing',
  'waiting',
  'released',
  'unconfirmed',
  'unclear',
  'found',
  'elsewhere',
  'foreign',
  'replaced',
  'unlisted',
  'noted',
] as const satisfies readonly Copy['state'][];

/** 다음 쪽이 없다고 하면서 센 수보다 적게 실은 답은 빠진 사진이 있어, 사본이 어떻게 되었는지 확인할 수 없다. */
const clear = (answer: Answer, project: string): boolean => {
  const issues = answer.passCopyIssues;
  if (!issues || issues.next !== null) return true;
  return (
    inPassFolder(answer, project).length >= (issues.inPassFolder ?? 0) &&
    STATES.every(
      (state) => issues.items.filter((copy) => copy.state === state).length >= (issues[state] ?? 0),
    )
  );
};

/**
 * 사본의 목록을 끝까지 실은 답이면 거기에 적힌 모든 사진. 서버가 옮길 수 없는 폴더의 사본처럼 서버의 개수에 들지 않는
 * 상태도 꺼냈다고 확인된 것은 아니므로 함께 넣는다. 합격이 취소되지 않은 사본은 넣지 않는다.
 */
const wholeList = (answer: Answer, project: string): string[] | null => {
  const issues = answer.passCopyIssues;
  // 경고는 있는데 목록이 없는 답은 어느 사진인지 말하지 않은 답이다.
  if (!issues) return answer.passCopyWarning ? null : [];
  if (issues.next !== null || !clear(answer, project)) return null;
  return issues.items
    .filter((copy) => !planned(copy))
    .map((copy) => place.photo(project, copy.run, copy.photoId));
};

export const WITHDRAWAL_SOURCES: readonly Source[] = [
  { method: 'decideInspection', act: onPhoto },
  { method: 'undoInspection', act: onPhoto },
  { method: 'settleInspection', act: onPhoto },
  { method: 'closeInspectionRecord', act: onPhoto },
  { method: 'cancelInspection', act: onRun },
  { part: 'site', method: 'reviewRegion', act: onPhoto },
  { part: 'site', method: 'controlWatch', act: onRun },
  { part: 'projectAccess', method: 'confirmLine', act: onLine },
  { part: 'projectAccess', method: 'settleLine', act: onLine },
  { part: 'field', method: 'recheckPasses', act: onDrift },
  { part: 'field', method: 'releaseHold', act: onDrift },
  { part: 'field', method: 'buildReference', act: onDrift },
  {
    method: 'getInspection',
    read: (answer, project, run: string) => [[place.run(project, run), answer]],
  },
  {
    method: 'listInspectionRows',
    read: (answer, project, run: string) =>
      (answer.items ?? []).map((row) => [place.photo(project, run, row.id), row]),
  },
  {
    method: 'operationsStatus',
    read: (answer, project) => [[place.project(project), answer]],
    known: (answer) => !answer.stopped && !answer.ledgerLoss,
    named: inPassFolder,
    listed: wholeList,
    copies: (answer, project) => ({
      count: answer.passCopyWarning ? (answer.passCopyIssues?.inPassFolder ?? 0) : 0,
      clear: clear(answer, project),
    }),
  },
];

const PARTS: readonly unknown[] = ['site', 'projectAccess', 'field'];
const books = new WeakMap<object, WithdrawalBook>();
const listening = new WeakSet<object>();

/** 이 Api로 보내고 읽은 답의 경고 */
export function withdrawalBook(api: Api): WithdrawalBook {
  let book = books.get(api);
  if (!book) books.set(api, (book = new WithdrawalBook()));
  return book;
}

type Method = (project: string, ...rest: never[]) => unknown;

function listened(method: Method, owner: object, source: Source, book: WithdrawalBook): Method {
  return (project, ...rest) => {
    const began = 'read' in source ? book.begin() : 0;
    const sent = method.call(owner, project, ...rest);
    // 나중에 보낸 요청의 답을 이미 썼거나 시간이 지나 거둔 요청(statusReads.ts)의 답은 적지 않는다.
    const dropped = () => rest.some((one: unknown) => one instanceof AbortSignal && one.aborted);
    if (!(sent instanceof Promise)) return sent;
    return sent.then((answer: Answer | null | undefined) => {
      if ('act' in source) book.acted(source.act(project, ...rest), answer);
      else if (answer && !dropped())
        book.read(
          began,
          source.read(answer, project, ...rest),
          source.known?.(answer) ?? true,
          source.named?.(answer, project),
          source.listed?.(answer, project),
          source.copies?.(answer, project),
        );
      return answer;
    });
  };
}

/** 답을 그대로 돌려주면서 경고만 적어 두는 Api */
export function withWithdrawals(api: Api): Api {
  if (listening.has(api)) return api;
  const book = new WithdrawalBook();
  const watch = <T extends object>(target: T, part?: Source['part']): T => {
    // 같은 함수에는 같은 것을 돌려준다: 화면은 함수와 묶음이 그대로인지로 다시 읽을지를 정한다.
    const made = new Map<PropertyKey, { of: unknown; is: unknown }>();
    return new Proxy(target, {
      get(owner, key) {
        const value: unknown = Reflect.get(owner, key);
        if (!value) return value;
        const nested = !part && PARTS.includes(key);
        const source = WITHDRAWAL_SOURCES.find((s) => s.part === part && s.method === key);
        if (!nested && !(source && typeof value === 'function')) return value;
        const prior = made.get(key);
        if (prior?.of === value) return prior.is;
        const is = nested
          ? watch(value as object, key as Source['part'])
          : listened(value as Method, owner, source!, book);
        made.set(key, { of: value, is });
        return is;
      },
    });
  };
  const watched = watch(api);
  books.set(watched, book);
  listening.add(watched);
  return watched;
}

/** `outer`의 함수를 그대로 옮겨 담은 Api. 답은 옮겨 온 함수가 이미 적으므로 같은 곳을 보게만 한다. */
export function sharingWithdrawals(api: Api, outer: Api): Api {
  if (!listening.has(api)) {
    books.set(api, withdrawalBook(outer));
    listening.add(api);
  }
  return api;
}
