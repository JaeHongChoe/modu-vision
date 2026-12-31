import { ApiError } from '../../api/types';
import { emptyDraft, type ReadingDraft } from '../../domain/reading';
import { SAVE_DELAY_MS, toServer, WindowDraft, type DraftApi } from './windowDraft';

/** 시험용: 서버 하나에 창을 여럿 연다. 창마다 sessionStorage가 따로 있고 localStorage는 브라우저마다 하나다. */
export function draftWorld() {
  const world = {
    server: null as { revision: string; draft: ReturnType<typeof toServer> } | null,
    n: 0,
    puts: 0,
    /** 서버에 닿지 않는다 */
    down: false,
    /** 저장은 닿았지만 답이 오지 않는다 */
    silent: false,
    /** 창의 저장소가 쓰기를 거절한다 */
    full: false,
    expiresAt: null as string | null,
    /** 읽기의 답을 늦춘다. 답의 내용은 요청할 때 정해진다 */
    readDelay: null as Promise<void> | null,
    refuse: null as ApiError | null,
    local: new Map<string, string>(),
  };
  const write = (draft: ReadingDraft) =>
    void (world.server = { revision: `r${++world.n}`, draft: toServer(draft) });
  const answer = () => ({
    revision: null,
    draft: null,
    ...world.server,
    expiresAt: world.expiresAt,
  });

  function open(session = new Map<string, string>(), { owner }: { owner?: string } = {}) {
    // 닫힌 문서는 답을 받지도 저장소에 쓰지도 않는다
    let alive = true;
    const whileOpen = <T>(work: Promise<T>) =>
      new Promise<T>((resolve, reject) => {
        work.then(
          (v) => alive && resolve(v),
          (e: unknown) => alive && reject(e),
        );
      });
    const site: DraftApi = {
      getRegionDraft: () =>
        whileOpen(
          (async () => {
            if (world.refuse) throw world.refuse;
            if (world.down) throw new ApiError('http-503', '연결 안 됨');
            const now = answer();
            await world.readDelay;
            return now;
          })(),
        ),
      putRegionDraft: (_, revision, draft) =>
        whileOpen(
          (async () => {
            world.puts++;
            if (world.refuse) throw world.refuse;
            if (world.down) throw new ApiError('unreachable', '연결 안 됨');
            if (revision !== (world.server?.revision ?? null))
              throw new ApiError('revision_conflict', '초안이 바뀌었습니다.');
            world.server = { revision: `r${++world.n}`, draft };
            if (world.silent) await new Promise(() => {});
            return answer();
          })(),
        ),
    };
    const store = (data: Map<string, string>, limited: boolean) => ({
      getItem: (key: string) => data.get(key) ?? null,
      setItem(key: string, value: string) {
        if (limited && world.full) throw new Error('QuotaExceededError');
        if (alive) data.set(key, value);
      },
      removeItem: (key: string) => void (alive && data.delete(key)),
    });
    const page = new WindowDraft(
      site,
      { projectId: 'p', owner, own: () => true },
      { unsent: store(session, true), old: store(world.local, false) },
    );
    page.open();
    const leave = async () => {
      if (page.get().sync.unsent) page.flush();
      for (let i = 0; i < 20; i++) await Promise.resolve();
      alive = false;
      page.signedOut();
    };
    return {
      page,
      session,
      sync: () => page.get().sync,
      ids: () => ids(page.get().draft),
      draw: (id: string) => page.update((d) => ({ ...d, regions: [...d.regions, region(id)] })),
      clear: () => page.update({ regions: [] }),
      /** 창을 닫는다. sessionStorage도 함께 사라진다 */
      close: leave,
      reload: async () => {
        await leave();
        return open(session, { owner });
      },
    };
  }
  return { world, write, open, server: () => ids(world.server?.draft) };
}

export type DraftWindow = ReturnType<ReturnType<typeof draftWorld>['open']>;

export const region = (id: string) => ({ id, rule: {}, box: null });
export const withRegions = (...names: string[]): ReadingDraft => ({
  ...emptyDraft(),
  referencePhotoId: 'p',
  regions: names.map(region),
});
export const ids = (d: { regions?: { id: string }[] } | null | undefined) =>
  (d?.regions ?? []).map((r) => r.id).join(' ');
/** 저장을 시작하고 답을 받을 만큼, 스스로 다시 시도하기에는 짧게 */
export const SAVED_MS = SAVE_DELAY_MS * 2;
/** 스스로 다시 시도하는 가장 긴 간격보다 길게 */
export const RETRIED_MS = 31_000;
export const OLD_KEY = 'mv-reading-draft:p';
