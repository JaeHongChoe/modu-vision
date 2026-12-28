import type { Annotation, Box } from '../api/types';
import { recoveryPrefix } from './maskRecovery';

/**
 * 종류가 없어져 저장하지 못한 박스를 이 브라우저에 남긴다. 화면을 떠나거나 창을 닫아도 그 사진을 다시 열면 박스가
 * 그대로 있고 종류를 묻는다. 저장하면 지우고, 사진이 없어졌거나 프로젝트를 일주일 넘게 찾지 못하면(GONE_AFTER_MS)
 * 그때도 지운다. 다른 계정이나 프로젝트의 박스는 읽지 않는다.
 */
export interface KeptBoxes {
  boxes: Box[];
  reviewed: boolean;
  /** 박스를 그린 바탕의 리비전 */
  revision: number | null;
  /** 그 바탕에 저장되어 있던 박스. 나머지가 아직 저장하지 못한 박스다. */
  stored: Box[];
  /**
   * 저장된 박스를 고친 내용을 버렸고, 사람이 아직 그 문장의 확인을 누르지 않았다. 남길 박스가 없어도 그때까지 둔다:
   * 이때 boxes와 stored는 서버의 박스이고, 비어 있을 수 있다.
   */
  lost?: boolean;
}

const KEY = 'mv-box-keep:';
/**
 * 서버가 프로젝트를 찾지 못한다고 답하기 시작한 지 이만큼 지나서도 같은 답이면 남긴 박스를 지운다. 프로젝트 폴더가 잠시
 * 보이지 않을 때도(연결이 끊긴 저장 장치) 서버는 같은 답을 하므로, 주말 동안 끊긴 프로젝트의 박스를 잃지 않게 일주일을
 * 둔다. 폴더는 있고 파일만 읽지 못할 때는 서버가 다르게 답하며, 그때는 세지 않는다.
 */
export const GONE_AFTER_MS = 7 * 24 * 60 * 60 * 1000;
/** 처음 찾지 못한 때를 적는 자리 */
const goneKey = (project: string, owner?: string) =>
  'mv-box-gone:' + recoveryPrefix(project, owner);
const prefix = (project: string, owner?: string) => KEY + recoveryPrefix(project, owner);

const valid = (v: unknown): v is KeptBoxes =>
  typeof v === 'object' &&
  v !== null &&
  Array.isArray((v as KeptBoxes).boxes) &&
  ((v as KeptBoxes).boxes.length > 0 || (v as KeptBoxes).lost === true) &&
  Array.isArray((v as KeptBoxes).stored);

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
    projectFound(project, owner); // 이 프로젝트를 열고 그렸다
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

/** 이 계정이 박스를 남긴 프로젝트 */
export function keptProjects(owner?: string): string[] {
  const found = new Set<string>();
  try {
    for (let i = 0; i < localStorage.length; i++) {
      const key = localStorage.key(i);
      if (!key?.startsWith(KEY)) continue;
      const parts = key.slice(KEY.length).split('/');
      const project = parts[0] === 'team' ? parts[2] : parts[0];
      if (project && key.startsWith(prefix(project, owner))) found.add(project);
    }
  } catch {
    /* 읽을 수 없으면 남긴 박스가 없는 것으로 본다 */
  }
  return [...found];
}

/** 프로젝트가 있다: 전에 찾지 못했던 때를 잊는다 */
export function projectFound(project: string, owner?: string): void {
  try {
    localStorage.removeItem(goneKey(project, owner));
  } catch {
    /* 무시 */
  }
}

/**
 * 서버가 프로젝트를 찾지 못했다. 처음이면 그때를 적고, 그때부터 GONE_AFTER_MS가 지났으면 이 프로젝트에 남긴 박스를 모두
 * 지운다.
 */
export function projectNotFound(project: string, owner?: string, now = Date.now()): void {
  try {
    const first = Number(localStorage.getItem(goneKey(project, owner)) ?? NaN);
    // 적힌 때가 없거나 읽을 수 없거나 앞날이면(시계를 고친 경우) 지금부터 센다.
    if (!(first <= now)) return localStorage.setItem(goneKey(project, owner), String(now));
    if (now - first < GONE_AFTER_MS) return;
    for (const key of Object.keys(localStorage))
      if (key.startsWith(prefix(project, owner))) localStorage.removeItem(key);
    localStorage.removeItem(goneKey(project, owner));
  } catch {
    /* 무시 */
  }
}

const same = (a: Box | undefined, b: Box | undefined) => JSON.stringify(a) === JSON.stringify(b);

/**
 * 남긴 박스를 지금 서버의 박스 위에 다시 놓는다. 그 사이 사진이 바뀌었으면 서버의 박스를 그대로 두고 저장하지 못한
 * 박스만 더한다: 저장되어 있다가 없어진 박스는 다른 사람이 지운 것이다. 바뀐 사진은 다시 확인해야 한다.
 * added는 더한 박스가 있는가, lost는 사람이 저장된 박스를 고치거나 지운 것이 서버의 박스에 없는가이다.
 */
export function restoreKept(
  kept: KeptBoxes,
  now: Annotation,
): { boxes: Box[]; reviewed: boolean; added: boolean; lost: boolean } {
  const lost = Boolean(kept.lost);
  if (kept.revision === (now.revision ?? null))
    return { boxes: kept.boxes, reviewed: kept.reviewed && now.reviewed, added: true, lost };
  const of = (boxes: Box[], id: string) => boxes.find((b) => b.id === id);
  const known = new Set([...kept.stored, ...now.boxes].map((b) => b.id));
  const unsaved = kept.boxes.filter((b) => !known.has(b.id));
  return {
    boxes: [...now.boxes, ...unsaved],
    reviewed: false,
    added: unsaved.length > 0,
    lost:
      lost ||
      kept.stored.some((was) => {
        const mine = of(kept.boxes, was.id);
        return !same(mine, was) && !same(mine, of(now.boxes, was.id));
      }),
  };
}
