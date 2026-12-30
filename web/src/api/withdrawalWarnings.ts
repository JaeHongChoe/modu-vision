import { place, WithdrawalBook, type Warned } from '../domain/withdrawal';
import type { Api } from './types';

/**
 * 합격 취소의 경고를 실을 수 있는 모든 답이 지나는 한 곳. 화면마다 답을 살피지 않으므로 어느 화면에서 보내거나 읽어도
 * 빠지지 않는다. 무엇을 남기고 거두는지는 domain/withdrawal.ts가 정한다.
 */
type Answer = Warned & {
  items?: (Warned & { id: number })[];
  stopped?: unknown;
  ledgerLoss?: unknown;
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
    }
);

const onPhoto = (project: string, run: string, photo: number) => place.photo(project, run, photo);
const onRun = (project: string, run: string) => place.run(project, run);
const onDrift = (project: string) => place.drift(project);
const onLine = (project: string, decision: string) => place.line(project, decision);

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
    if (!(sent instanceof Promise)) return sent;
    return sent.then((answer: Answer | null | undefined) => {
      if ('act' in source) book.acted(source.act(project, ...rest), answer);
      else if (answer)
        book.read(began, source.read(answer, project, ...rest), source.known?.(answer) ?? true);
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
