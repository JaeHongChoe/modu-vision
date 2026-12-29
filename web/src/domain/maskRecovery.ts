import type { MaskStroke } from '../api/segmentation';

/**
 * 저장하지 않은 마스크 획의 복구본 (이 브라우저의 IndexedDB, 사진과 탭별).
 * 저장 모델은 그대로다: 획은 저장해야 서버에 기록된다. 복구본은 실수로 새로 고치거나 창이 닫혔을 때 다시 열면 복원을
 * 묻기 위한 것이며, 저장하거나 버리면 지운다. 저장소를 쓸 수 없으면(사생활 보호 창 등) 아무 일도 하지 않는다.
 */
export interface MaskRecovery {
  strokes: MaskStroke[];
  /** 획을 그린 바탕 마스크의 리비전 */
  revision: number;
  /** 마지막으로 남긴 시각 (ms) */
  at: number;
}

export interface RecoveryStore<T = MaskRecovery> {
  get(key: string): Promise<T | null>;
  put(key: string, value: T): Promise<void>;
  keys(base: string): Promise<string[]>;
  delete(key: string, expected?: T): Promise<void>;
}

// 팀의 옛 키에는 작성자 정보가 없다. 다른 계정으로 넘기거나 지우지 않는다.
// 단일 사용에서는 기존 사진별 복구본을 계속 읽는다.
export const recoveryPrefix = (project: string, owner?: string) =>
  owner === undefined ? `${project}/` : `team/${encodeURIComponent(owner)}/${project}/`;

export const recoveryKey = (project: string, photo: string, owner?: string) =>
  recoveryPrefix(project, owner) + photo;

let writer: string | undefined;
export function recoveryWriter(): string {
  if (writer) return writer;
  const id = Array.from(crypto.getRandomValues(new Uint32Array(4))).join('-');
  try {
    // A new tab can inherit the opener's sessionStorage. Reuse only on reload.
    const navigation = performance.getEntriesByType('navigation')[0] as PerformanceNavigationTiming;
    writer = (navigation?.type === 'reload' && sessionStorage.getItem('mv-mask-tab')) || id;
    sessionStorage.setItem('mv-mask-tab', writer);
  } catch {
    writer = id;
  }
  return writer;
}

export async function newestCopy<T extends { at: number }>(store: RecoveryStore<T>, base: string) {
  const copies = await Promise.all(
    (await store.keys(base)).map(async (key) => {
      const copy = await store.get(key);
      return copy && { ...copy, key, base };
    }),
  );
  return copies.filter((copy) => copy !== null).sort((a, b) => b.at - a.at)[0] ?? null;
}

/** 브라우저 저장소가 답하지 않으면 이만큼만 기다리고 복구본 없이 편집을 연다. */
export const LOOKUP_LIMIT_MS = 2000;

/** 사진을 열 때의 첫 찾기. 늦게 온 복구본은 지우지 않으므로 사진을 다시 열면 다시 묻는다. */
export async function openingCopy<T extends { at: number }>(store: RecoveryStore<T>, base: string) {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const limit = new Promise<null>((resolve) => {
    timer = setTimeout(() => resolve(null), LOOKUP_LIMIT_MS);
  });
  try {
    return await Promise.race([newestCopy(store, base), limit]);
  } finally {
    clearTimeout(timer);
  }
}

const DB = 'mv-mask-recovery';
const STORE = 'strokes';

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE);
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error ?? new Error('indexeddb'));
  });
}

function run<T>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  return open().then(
    (db) =>
      new Promise<T>((resolve, reject) => {
        const tx = db.transaction(STORE, mode);
        const req = fn(tx.objectStore(STORE));
        tx.oncomplete = () => {
          db.close();
          resolve(req.result);
        };
        tx.onerror = tx.onabort = () => {
          db.close();
          reject(tx.error ?? new Error('indexeddb'));
        };
      }),
  );
}

/** 복구할 사진을 찾을 때 다른 계정이나 프로젝트의 획을 읽지 않는다. */
export async function recoveryPhotos(project: string, owner?: string): Promise<Set<string>> {
  const prefix = recoveryPrefix(project, owner);
  try {
    const keys = await run('readonly', (s) =>
      s.getAllKeys(IDBKeyRange.bound(prefix, prefix + '\uffff')),
    );
    return new Set(
      keys.flatMap((k) => (typeof k === 'string' ? [k.slice(prefix.length).split('/')[0]!] : [])),
    );
  } catch {
    return new Set();
  }
}

export const recoveryChange = 'mv-mask-recovery-change';

const valid = (v: unknown): v is MaskRecovery =>
  typeof v === 'object' &&
  v !== null &&
  Array.isArray((v as MaskRecovery).strokes) &&
  typeof (v as MaskRecovery).revision === 'number' &&
  typeof (v as MaskRecovery).at === 'number';

/** 브라우저의 IndexedDB. 없거나 실패하면 조용히 넘어간다 (편집은 막지 않는다). */
export function recoveryStore<T extends object>(
  accept: (value: unknown) => value is T,
): RecoveryStore<T> {
  return {
    async get(key) {
      try {
        if (typeof indexedDB === 'undefined') return null;
        const v = await run('readonly', (s) => s.get(key));
        return accept(v) ? v : null;
      } catch {
        return null;
      }
    },
    async put(key, value) {
      try {
        if (typeof indexedDB === 'undefined') return;
        await run('readwrite', (s) => s.put(value, key));
        window.dispatchEvent(new Event(recoveryChange));
      } catch {
        /* 저장소를 못 쓰면 복구본 없이 편집한다 */
      }
    },
    async keys(base) {
      try {
        const keys = await run('readonly', (s) =>
          s.getAllKeys(IDBKeyRange.bound(base, base + '/\uffff')),
        );
        return keys.filter(
          (k): k is string => typeof k === 'string' && (k === base || k.startsWith(base + '/')),
        );
      } catch {
        return [];
      }
    },
    async delete(key, expected) {
      try {
        if (typeof indexedDB === 'undefined') return;
        await run('readwrite', (s) => {
          const req = s.get(key);
          req.onsuccess = () => {
            // A writer in another tab may have added strokes since this offer.
            if (
              !expected ||
              (req.result &&
                Object.entries(expected).every(
                  ([field, value]) =>
                    field === 'key' ||
                    field === 'base' ||
                    JSON.stringify(req.result[field]) === JSON.stringify(value),
                ))
            )
              s.delete(key);
          };
          return req;
        });
        window.dispatchEvent(new Event(recoveryChange));
      } catch {
        /* 무시 */
      }
    },
  };
}
export const browserRecovery = recoveryStore(
  (v): v is MaskRecovery => valid(v) && v.strokes.length > 0,
);

/** 시험용: 메모리에만 두는 저장소 */
export function memoryRecovery(): RecoveryStore & { data: Map<string, MaskRecovery> } {
  const data = new Map<string, MaskRecovery>();
  return {
    data,
    get: async (k) => data.get(k) ?? null,
    put: async (k, v) => void data.set(k, v),
    keys: async (base) => [...data.keys()].filter((k) => k === base || k.startsWith(base + '/')),
    delete: async (k, expected) => {
      if (!expected || data.get(k)?.at === expected.at) data.delete(k);
    },
  };
}
