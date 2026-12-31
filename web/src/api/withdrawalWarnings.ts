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
      /** 프로젝트를 읽은 답이 사본에 대해 말한 것 */
      copies?: (answer: Answer, project: string) => Copies;
    }
);

const onPhoto = (project: string, run: string, photo: number) => place.photo(project, run, photo);
const onRun = (project: string, run: string) => place.run(project, run);
const onDrift = (project: string) => place.drift(project);
const onLine = (project: string, decision: string) => place.line(project, decision);

type Copy = PassCopyIssues['items'][number];
/**
 * 합격이 끝난 사진의 사본이 합격 폴더에 남아 있는지는 서버가 행마다 말한다(inPassFolder). 화면은 상태나 폴더로 짐작하지 않는다.
 * 이 수가 세는 것은 대기 행뿐이므로, 대기 행에 이 값이 없으면 이전 버전의 서버가 보낸 답이다 (clear).
 */
const inPassFolder = (copy: Copy) => copy.inPassFolder === true;
const ofState = (state: Copy['state']) => (copy: Copy) => copy.state === state;
const folderChanged = (copy: Copy) => copy.folderChanged === true;
/**
 * 합격 폴더에 남았다고 세지는 않지만 방금 취소한 사진의 표시를 붙드는 종류. 사람이 찾아야 하는 사본이다. `holds`가 있으면 그
 * 가운데 일부만 붙든다. 게시 여부를 모르는 합격(unclear)과, 합격 폴더를 떠난 대기 사본은 붙들지 않는다.
 */
const FOR_PERSON: {
  count: 'missing' | 'released' | 'unconfirmed' | 'found' | 'folderChanged';
  rows: (copy: Copy) => boolean;
  holds?: (copy: Copy) => boolean;
}[] = [
  { count: 'missing', rows: ofState('missing') },
  { count: 'released', rows: ofState('released') },
  { count: 'unconfirmed', rows: ofState('unconfirmed') },
  { count: 'found', rows: ofState('found'), holds: (copy) => copy.place === '합격' },
  // 다시 합격이 된 사진의 사본은 취소가 아니다.
  { count: 'folderChanged', rows: folderChanged, holds: (copy) => copy.target !== '합격' },
];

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
 * 맞지 않는 답이다. 빠뜨려도 되는 수는 있을 때만 견준다. 대기 행이 inPassFolder를 싣지 않은 답(이전 버전의 서버)도 어느
 * 사본이 합격 폴더에 있는지 말하지 않았으므로 견줄 수 없다. moved와 acknowledged는 목록에 싣지 않는 사본의 수이므로 견주지 않는다.
 */
const clear = ({ passCopyIssues: issues }: Answer): boolean => {
  if (!issues) return true;
  if ([issues.next, issues.missing, issues.waiting].includes(undefined)) return false;
  if (issues.items.some((copy) => copy.state === 'waiting' && copy.inPassFolder === undefined))
    return false;
  const agrees = (count: number | undefined, counts: (copy: Copy) => boolean) => {
    const rows = issues.items.filter(counts).length;
    return count === undefined || (issues.next === null ? rows === count : rows <= count);
  };
  return (
    STATES.every((state) => agrees(issues[state], ofState(state))) &&
    agrees(issues.inPassFolder, inPassFolder) &&
    agrees(issues.folderChanged, folderChanged)
  );
};

/** 프로젝트를 읽은 답이 사본에 대해 말한 것. 한 종류의 행이 그 수만큼 실렸으면 다음 쪽에는 그 종류가 없다. */
const copiesOf = (answer: Answer, project: string): Copies => {
  const issues = answer.passCopyIssues;
  // 경고는 있는데 목록이 없는 답은 어느 사진인지 말하지 않은 답이다.
  const silent = !issues && Boolean(answer.passCopyWarning);
  const listed = (which: (copy: Copy) => boolean) => issues?.items.filter(which).length ?? 0;
  const settled = (count: number | undefined, rows: (copy: Copy) => boolean) =>
    issues ? (count === undefined ? issues.next === null : listed(rows) === count) : !silent;
  const count = issues?.inPassFolder ?? (answer.passCopyWarning ? null : 0);
  return {
    count,
    clear: clear(answer),
    inPass: photosOf(answer, project, inPassFolder),
    passSettled: settled(count ?? undefined, inPassFolder),
    others: FOR_PERSON.flatMap(({ rows, holds = () => true }) =>
      photosOf(answer, project, (copy) => rows(copy) && holds(copy)),
    ),
    othersSettled: FOR_PERSON.every((kind) => settled(issues?.[kind.count], kind.rows)),
    otherCount: FOR_PERSON.reduce(
      (sum, kind) => sum + (issues?.[kind.count] ?? listed(kind.rows)),
      0,
    ),
  };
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
    copies: copiesOf,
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
