import {
  place,
  WithdrawalBook,
  type Copies,
  type CopyLists,
  type Warned,
} from '../domain/withdrawal';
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
  /** 사람이 이어 읽은 사본의 다음 목록 */
  | { follows: (held: CopyLists, answer: PassCopyIssues | null) => CopyLists | null }
  | {
      read: (answer: Answer, project: string, ...rest: never[]) => [string, Warned][];
      /** 경고가 없다는 답을 믿을 수 있는가 */
      known?: (answer: Answer) => boolean | 'copies';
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

// 이전 서버는 합격 폴더 자체를 찾지 못한 경우를 따로 말하지 않는다.
export type CopySummary = PassCopyIssues & { passFolderMissing?: number };
export type Copy = PassCopyIssues['items'][number] & { passFolderMissing?: boolean };
/**
 * 사본이 사진에 경고를 띄우는지(warnsPhoto), 합격이 끝난 사진의 사본이 합격 폴더에 남아 있을 수 있는지(inPassFolder)는 서버가
 * 행마다 말한다. 화면은 상태나 폴더로 짐작하지 않는다.
 */
const warnsPhoto = (copy: Copy) => copy.warnsPhoto === true;
const inPassFolder = (copy: Copy) => copy.inPassFolder === true;
const ofState = (state: Copy['state']) => (copy: Copy) => copy.state === state;
const folderChanged = (copy: Copy) => copy.folderChanged === true;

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
 * 맞지 않는 답이다. warnsPhoto의 수가 없으면 첫 쪽에 어떤 행이 있든 이전 버전의 서버가 보낸 답이다. 빠뜨려도 되는 수는 있을
 * 때만 견준다. 합격 폴더에 남아 있을 수 있는 사본은 모두 사진에 경고를 띄운다. moved와 acknowledged는 목록에 싣지 않는 사본의 수이므로 견주지 않는다.
 */
const clear = ({ passCopyIssues: issues }: Answer): boolean => {
  if (!issues) return true;
  if ([issues.next, issues.missing, issues.waiting, issues.warnsPhoto].includes(undefined))
    return false;
  const absent = (issues as CopySummary).passFolderMissing;
  if (absent !== undefined && (!Number.isInteger(absent) || absent < 0 || absent > issues.missing))
    return false;
  if (issues.items.some((copy) => inPassFolder(copy) && !warnsPhoto(copy))) return false;
  if ((issues.inPassFolder ?? 0) > issues.warnsPhoto) return false;
  const agrees = (count: number | undefined, counts: (copy: Copy) => boolean) => {
    const rows = issues.items.filter(counts).length;
    return count === undefined || (issues.next === null ? rows === count : rows <= count);
  };
  return (
    STATES.every((state) => agrees(issues[state], ofState(state))) &&
    agrees(issues.warnsPhoto, warnsPhoto) &&
    agrees(issues.inPassFolder ?? 0, inPassFolder) &&
    agrees(issues.folderChanged, folderChanged) &&
    agrees(absent, (copy) => copy.state === 'missing' && copy.passFolderMissing === true) &&
    (absent === undefined ||
      agrees(
        issues.missing - absent,
        (copy) => copy.state === 'missing' && copy.passFolderMissing === false,
      ))
  );
};

/** 사진 한 장의 사본이 다시 만들어지고 다시 거둬질 수 있고, 한 사본에 확인할 일이 둘일 수 있다 */
export const copyKey = (copy: Copy) =>
  `${copy.run}-${copy.photoId}-${copy.publication ?? ''}-${copy.finding ?? ''}`;
/** 목록에 실리는 모든 종류의 수를 합한 것 */
export const copyTotal = (issues: PassCopyIssues) =>
  STATES.reduce((sum, state) => sum + (issues[state] ?? 0), 0);

export const listKey = (issues: PassCopyIssues) => JSON.stringify(issues);
export interface IssueLists extends CopyLists {
  first: PassCopyIssues;
  rows: Copy[];
}
export const firstLists = (issues: PassCopyIssues): IssueLists => ({
  key: listKey(issues),
  first: issues,
  rows: issues.items,
  next: issues.next ?? null,
});
/** 책에 적힌 목록. 적는 곳은 이 파일뿐이므로 행의 모양이 정해져 있다. */
export const listsOf = (book: WithdrawalBook, project: string) =>
  book.lists(project) as IssueLists | null;

/**
 * 읽은 목록에 다음 목록을 잇는다. 그 답의 수가 첫 답과 다르거나, 이미 있는 행을 다시 싣거나, 끝이라면서 행이 수만큼 되지 않으면
 * 그 사이에 목록이 바뀐 것이므로 null이다. 첫 답부터 수와 행이 맞지 않았으면(이전 서버) 끝의 수는 견주지 않는다.
 */
export function followed(held: IssueLists, page: PassCopyIssues | null): IssueLists | null {
  if (!page) return null;
  const { first } = held;
  const same = [
    ...STATES,
    'warnsPhoto' as const,
    'inPassFolder' as const,
    'folderChanged' as const,
  ].every((count) => (first[count] ?? 0) === (page[count] ?? 0));
  const next = page.next ?? null;
  const rows = [...held.rows, ...page.items];
  const goesOn = next === null || (page.items.length > 0 && next > (held.next ?? 0));
  const whole = { ...first, items: rows, next };
  if ((first as CopySummary).passFolderMissing !== (page as CopySummary).passFolderMissing)
    return null;
  if (!same || !goesOn || new Set(rows.map(copyKey)).size < rows.length) return null;
  if (clear({ passCopyIssues: first }) && !clear({ passCopyIssues: whole })) return null;
  return { ...held, rows, next };
}

/** 아직 읽지 않은 행의 수. 첫 답의 수를 믿을 수 있고 다음 목록이 있을 때만 말하고, 아니면 0이다. */
export const remaining = (lists: IssueLists, stale: boolean) =>
  stale || lists.next === null || !clear({ passCopyIssues: lists.first })
    ? 0
    : Math.max(0, copyTotal(lists.first) - lists.rows.length);

/** 프로젝트를 읽은 답이 사본에 대해 말한 것. 한 종류의 행이 그 수만큼 실렸으면 다음 쪽에는 그 종류가 없다. */
const copiesOf = (answer: Answer, project: string): Copies => {
  const issues = answer.passCopyIssues;
  // 경고는 있는데 목록이 없는 답은 어느 사진인지 말하지 않은 답이다.
  const silent = !issues && Boolean(answer.passCopyWarning);
  const listed = (which: (copy: Copy) => boolean) => issues?.items.filter(which).length ?? 0;
  const settled = (count: number | null, rows: (copy: Copy) => boolean) =>
    issues ? listed(rows) === count : !silent;
  const unsaid = answer.passCopyWarning ? null : 0;
  const count = issues?.inPassFolder ?? (issues ? 0 : unsaid);
  const warned = issues ? (issues.warnsPhoto ?? null) : unsaid;
  return {
    lists: issues ? firstLists(issues) : null,
    count,
    clear: clear(answer),
    passSettled: settled(count, inPassFolder),
    warned,
    warns: photosOf(answer, project, warnsPhoto),
    warnsSettled: settled(warned, warnsPhoto),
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
    method: 'listInspections',
    // inspection_warnings는 목록에 실린 검사의 사본만 다시 확인한다. 통보가 끝났다는 근거는 없다.
    known: () => 'copies',
    read: (answer, project) =>
      (answer as (Warned & { id: string })[]).map((run) => [place.run(project, run.id), run]),
  },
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
        ? photosOf(answer, project, warnsPhoto).map((at) => [
            at,
            { passCopyWarning: answer.passCopyWarning },
          ])
        : [],
    copies: copiesOf,
  },
  {
    method: 'listPassCopies',
    follows: (held, answer) => followed(held as IssueLists, answer),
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
    const began = 'act' in source ? 0 : book.begin();
    const sent = method.call(owner, project, ...rest);
    // 나중에 보낸 요청의 답을 이미 썼거나 시간이 지나 거둔 요청(statusReads.ts)의 답은 적지 않는다.
    const dropped = () => rest.some((one: unknown) => one instanceof AbortSignal && one.aborted);
    if (!(sent instanceof Promise)) return sent;
    const observed = sent.then((answer: Answer | null | undefined) => {
      if ('act' in source) book.acted(source.act(project, ...rest), answer);
      else if ('follows' in source) {
        const page = (answer ?? null) as PassCopyIssues | null;
        book.followed(
          project,
          began,
          Number(rest[0]),
          (held) => source.follows(held, page),
          photosOf({ passCopyIssues: page }, project, warnsPhoto),
        );
      } else if (answer && !dropped())
        book.read(
          began,
          source.read(answer, project, ...rest),
          source.known?.(answer) ?? true,
          source.named?.(answer, project),
          source.copies?.(answer, project),
        );
      return answer;
    });
    return book.track(observed);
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
