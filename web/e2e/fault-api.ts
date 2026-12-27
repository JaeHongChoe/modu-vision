import { ApiError } from '../src/api';
import { createFakeApi as create, type FakeOptions } from '../src/api/fake';

export { parseFakeOptions } from '../src/api/fake';

/** 시험이 바꾸는 요청. 다른 요청은 가짜 서버가 그대로 답한다. */
const WATCHED = [
  'getInspection',
  'listInspections',
  'getProject',
  'listInspectionRows',
  'decideInspection',
  'closeInspectionRecord',
] as const;
type Watched = (typeof WATCHED)[number];

export interface RunFaults {
  /** 화면을 거치지 않고 부르는 가짜 서버. 검사를 시작할 수 없는 역할의 화면을 준비할 때 쓴다. */
  api: ReturnType<typeof create>;
  /** 이 요청을 거절한다. 실제 연결 계층과 같은 오류 형식이다. */
  refuse: Partial<Record<Watched, { code: string; message: string }>>;
  /** 응답을 화면에 주기 전에 고친다. */
  change: Partial<Record<Watched, (value: never, ...args: never[]) => unknown>>;
  /** 가짜 서버 대신 답한다. 예시 자료에 없는 검사(종류 분류)의 확정을 받을 때 쓴다. */
  instead: Partial<Record<Watched, (...args: never[]) => unknown>>;
  /** 요청한 시각 (ms) */
  asked: Record<Watched, number[]>;
}

declare global {
  interface Window {
    runFaults: RunFaults;
  }
}

/** src/main.tsx의 가짜 서버를 대신한다 (fault-app.ts). 연결이 끊긴 때와 번호가 건너뛴 기록을 만든다. */
export function createFakeApi(options: FakeOptions) {
  const api = create(options);
  const faults: RunFaults = {
    api,
    refuse: {},
    change: {},
    instead: {},
    asked: {
      getInspection: [],
      listInspections: [],
      getProject: [],
      listInspectionRows: [],
      decideInspection: [],
      closeInspectionRecord: [],
    },
  };
  window.runFaults = faults;
  return new Proxy(api, {
    get(target, name, receiver) {
      const value: unknown = Reflect.get(target, name, receiver);
      const watched = WATCHED.find((w) => w === name);
      if (!watched || typeof value !== 'function') return value;
      return async (...args: never[]) => {
        faults.asked[watched].push(performance.now());
        const refused = faults.refuse[watched];
        if (refused) throw new ApiError(refused.code, refused.message);
        const answer: unknown = await (faults.instead[watched] ?? value).apply(target, args);
        const change = faults.change[watched];
        return change ? change(answer as never, ...args) : answer;
      };
    },
  });
}
