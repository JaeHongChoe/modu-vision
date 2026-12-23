import type { Box } from '../api/types';
import { recoveryPrefix } from './maskRecovery';

/**
 * 종류가 없어져 저장하지 못한 박스를 이 브라우저에 남긴다. 화면을 떠나거나 창을 닫아도 그 사진을 다시 열면 박스가
 * 그대로 있고 종류를 묻는다. 저장하면 지운다. 다른 계정이나 프로젝트의 박스는 읽지 않는다.
 */
export interface KeptBoxes {
  boxes: Box[];
  reviewed: boolean;
  /** 박스를 그린 바탕의 리비전 */
  revision: number | null;
}

const prefix = (project: string, owner?: string) => `mv-box-keep:${recoveryPrefix(project, owner)}`;

const valid = (v: unknown): v is KeptBoxes =>
  typeof v === 'object' &&
  v !== null &&
  Array.isArray((v as KeptBoxes).boxes) &&
  (v as KeptBoxes).boxes.length > 0;

export function keptBoxes(project: string, owner?: string): Map<string, KeptBoxes> {
  const found = new Map<string, KeptBoxes>();
  const start = prefix(project, owner);
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (!key?.startsWith(start)) continue;
      const value: unknown = JSON.parse(localStorage.getItem(key) ?? 'null');
      if (valid(value)) found.set(key.slice(start.length), value);
    }
  } catch {
    /* 읽을 수 없으면 남긴 박스가 없는 것으로 본다 */
  }
  return found;
}

/** 남겼으면 true. 저장 공간이 없으면 false이고, 화면은 떠나기 전에 묻는다. */
export function keepBoxes(
  project: string,
  photo: string,
  value: KeptBoxes,
  owner?: string,
): boolean {
  try {
    localStorage.setItem(prefix(project, owner) + photo, JSON.stringify(value));
    return true;
  } catch {
    return false;
  }
}

export function dropKept(project: string, photo: string, owner?: string): void {
  try {
    localStorage.removeItem(prefix(project, owner) + photo);
  } catch {
    /* 무시 */
  }
}

/** 남긴 박스를 지금 서버의 박스 위에 다시 놓는다. 그 사이 사진이 바뀌었으면 서버에 없는 박스만 더한다. */
export function restoreKept(kept: KeptBoxes, stored: { boxes: Box[]; revision?: number }): Box[] {
  if (kept.revision === (stored.revision ?? null)) return kept.boxes;
  const ids = new Set(stored.boxes.map((b) => b.id));
  return [...stored.boxes, ...kept.boxes.filter((b) => !ids.has(b.id))];
}
