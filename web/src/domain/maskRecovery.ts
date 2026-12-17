import type { MaskStroke } from '../api/segmentation';

/**
 * 저장하지 않은 마스크 획의 복구본 (이 브라우저의 IndexedDB, 사진마다 하나).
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

export interface RecoveryStore {
  get(key: string): Promise<MaskRecovery | null>;
  put(key: string, value: MaskRecovery): Promise<void>;
  delete(key: string): Promise<void>;
}

// 팀의 옛 키에는 작성자 정보가 없다. 다른 계정으로 넘기거나 지우지 않는다.
// 단일 사용에서는 기존 사진별 복구본을 계속 읽는다.
export const recoveryPrefix = (project: string, owner?: string) =>
  owner === undefined ? `${project}/` : `team/${encodeURIComponent(owner)}/${project}/`;

export const recoveryKey = (project: string, photo: string, owner?: string) =>
  recoveryPrefix(project, owner) + photo;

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
    return new Set(keys.flatMap((k) => (typeof k === 'string' ? [k.slice(prefix.length)] : [])));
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
export const browserRecovery: RecoveryStore = {
  async get(key) {
    try {
      if (typeof indexedDB === 'undefined') return null;
      const v = await run('readonly', (s) => s.get(key));
      return valid(v) && v.strokes.length > 0 ? v : null;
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
  async delete(key) {
    try {
      if (typeof indexedDB === 'undefined') return;
      await run('readwrite', (s) => s.delete(key));
      window.dispatchEvent(new Event(recoveryChange));
    } catch {
      /* 무시 */
    }
  },
};

/** 시험용: 메모리에만 두는 저장소 */
export function memoryRecovery(): RecoveryStore & { data: Map<string, MaskRecovery> } {
  const data = new Map<string, MaskRecovery>();
  return {
    data,
    get: async (k) => data.get(k) ?? null,
    put: async (k, v) => void data.set(k, v),
    delete: async (k) => void data.delete(k),
  };
}
