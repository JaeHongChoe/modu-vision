import { place, WithdrawalBook, type Copies, type Warned } from '../domain/withdrawal';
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
      /** 사본의 목록을 끝까지 실은 답이면 거기에 적힌, 합격이 취소된 사본의 사진. 아니면 null */
      listed?: (answer: Answer, project: string) => { inPass: string[]; other: string[] } | null;
      /** 합격 폴더에 남은 사본의 수와, 답의 수와 목록이 서로 맞는가 */
      copies?: (answer: Answer) => Copies;
    }
);

const onPhoto = (project: string, run: string, photo: number) => place.photo(project, run, photo);
const onRun = (project: string, run: string) => place.run(project, run);
const onDrift = (project: string) => place.drift(project);
const onLine = (project: string, decision: string) => place.line(project, decision);

type Copy = PassCopyIssues['items'][number];
/**
 * 합격이 아니게 되었는데 사본이 아직 합격 폴더에 있다 (서버의 inPassFolder와 같은 조건). 옮길 곳이 없는 사본은 합격 폴더에
 * 넣으려던 것으로, 넣었는지 확인되지 않았을 뿐 합격이 취소되지 않았다.
 */
const inPassFolder = (copy: Copy) =>
  copy.state === 'waiting' &&
  copy.place === '합격' &&
  Boolean(copy.target) &&
  copy.target !== '합격' &&
  !copy.folderChanged;
/**
 * 합격이 취소된 사본이지만 합격 폴더에 있다고는 하지 않은 것과, 합격 기록 없이 합격 폴더에 있는 파일. 사람이 찾아야 하므로
 * 방금 취소한 사진의 표시는 남긴다. 게시 여부를 모르는 합격(unclear)과 다시 합격이 된 사본은 취소가 아니다.
 */
const withdrawn = (copy: Copy) =>
  copy.state === 'missing' ||
  copy.state === 'released' ||
  copy.state === 'unconfirmed' ||
  (copy.state === 'waiting' && Boolean(copy.target) && copy.target !== '합격') ||
  (copy.state === 'found' && copy.place === '합격');

const photosOf = (answer: Answer, project: string, which: (copy: Copy) => boolean) =>
  (answer.passCopyIssues?.items ?? [])
    .filter(which)
    .map((copy) => place.photo(project, copy.run, copy.photoId));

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

/**
 * 답의 수와 목록이 서로 맞는가. 목록을 끝까지 실었으면 말한 수마다 그 수가 세는 행의 수와 같아야 하고, 다음 쪽이 있으면
 * 행이 수보다 많지 않아야 한다. 반드시 실어야 하는 수(missing, waiting)나 다음 쪽의 번호(next)를 빠뜨린 답은 견줄 수 없으므로
 * 맞지 않는 답이다. 빠뜨려도 되는 수는 있을 때만 견준다. moved와 acknowledged는 목록에 싣지 않는 사본의 수이므로 견주지 않는다.
 */
const clear = ({ passCopyIssues: issues }: Answer): boolean => {
  if (!issues) return true;
  if ([issues.next, issues.missing, issues.waiting].includes(undefined)) return false;
  const agrees = (count: number | undefined, counts: (copy: Copy) => boolean) => {
    const rows = issues.items.filter(counts).length;
    return count === undefined || (issues.next === null ? rows === count : rows <= count);
  };
  return (
    STATES.every((state) => agrees(issues[state], (copy) => copy.state === state)) &&
    agrees(issues.inPassFolder, inPassFolder) &&
    agrees(issues.folderChanged, (copy) => Boolean(copy.folderChanged))
  );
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
    named: (answer, project) =>
      answer.passCopyWarning
        ? photosOf(answer, project, inPassFolder).map((at) => [
            at,
            { passCopyWarning: answer.passCopyWarning },
          ])
        : [],
    listed: (answer, project) => {
      // 경고는 있는데 목록이 없는 답은 어느 사진인지 말하지 않은 답이다.
      if (answer.passCopyIssues ? answer.passCopyIssues.next !== null : answer.passCopyWarning)
        return null;
      return {
        inPass: photosOf(answer, project, inPassFolder),
        other: photosOf(answer, project, withdrawn),
      };
    },
    copies: (answer) => ({
      count: answer.passCopyWarning ? (answer.passCopyIssues?.inPassFolder ?? null) : 0,
      clear: clear(answer),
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
          source.copies?.(answer),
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
