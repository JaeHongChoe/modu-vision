import type { Photo } from '../api/types';
import { labelKey } from './dataset';

/**
 * 크게 보기에서 숫자 키로 이름표를 붙이는 일의 규칙. 화면은 이 함수들이 정한 대로만 움직인다.
 *
 * - 숫자 키 하나는 크게 보기가 열려 있는 동안 한 종류만 뜻한다 (holdKeys).
 * - 이름표를 붙인 사진도 이 보기의 제자리에 남는다. 그래서 '이전'은 방금 붙인 사진을 열고 '다음'은 같은 길로 돌아온다 (viewOrder).
 * - 저장하는 동안 누른 키는 그때 보던 사진에 쓰거나, 쓰지 않았다고 말한다 (pressDuringSave).
 */

/* ---------- 숫자 키 ---------- */

export interface Kind {
  id: string;
  name: string;
}

/** 한 글자 키로 고를 수 있는 종류의 수 */
export const KEY_COUNT = 9;

/**
 * 보기를 연 때의 키(held)를 그대로 두고 그 뒤에 생긴 종류를 끝에 더한다. 없어진 종류의 자리도 비워 두고 당기지 않는다.
 * 바뀐 것이 없으면 받은 목록을 그대로 돌려준다.
 */
export function holdKeys(held: readonly Kind[], kinds: readonly Kind[]): readonly Kind[] {
  const known = new Set(held.map((k) => k.id));
  const added = kinds.filter((k) => !known.has(k.id));
  return added.length ? [...held, ...added.map(({ id, name }) => ({ id, name }))] : held;
}

/** 종류의 숫자 키. 열째부터는 키가 없다 */
export function keyOf(held: readonly Kind[], id: string): string | null {
  const at = held.findIndex((k) => k.id === id);
  return at >= 0 && at < KEY_COUNT ? String(at + 1) : null;
}

/* ---------- 이전, 다음 ---------- */

/**
 * 크게 보기의 사진 순서. 칸(bin)에서 빠졌어도 이 보기에서 이름표를 붙인 사진(own)은 제자리에 남긴다.
 * 다른 사람이 옮기거나 제외한 사진은 빠지고, 새로 받은 사진은 칸에서 바로 앞에 있는 사진 뒤에 들어간다.
 */
export function viewOrder(
  before: readonly string[],
  bin: readonly string[],
  own: ReadonlySet<string>,
): readonly string[] {
  const present = new Set(bin);
  const kept = before.filter((id) => present.has(id) || own.has(id));
  const known = new Set(kept);
  const following = new Map<string | null, string[]>();
  let last: string | null = null;
  for (const id of bin) {
    if (known.has(id)) last = id;
    else following.set(last, [...(following.get(last) ?? []), id]);
  }
  if (!following.size && kept.length === before.length) return before;
  // 마지막 사진에 이름표를 붙여 칸에서 빠져도, 뒤늦게 도착한 다음 쪽은 그 사진 뒤로 잇는다.
  const tail = following.get(last) ?? [];
  following.delete(last);
  return [
    ...(following.get(null) ?? []),
    ...kept.flatMap((id) => [id, ...(following.get(id) ?? [])]),
    ...tail,
  ];
}

/**
 * 이름표를 붙인 뒤 열 사진: 뒤에 있는 사진 가운데 이 보기에서 아직 이름표를 붙이지 않은 첫 사진.
 * 없으면 null이고 보던 사진에 머문다. 그 자리에서 되돌릴 수 있어야 하기 때문이다.
 */
export function nextToLabel(
  order: readonly string[],
  from: string,
  labelled: ReadonlySet<string>,
): string | null {
  const at = order.indexOf(from);
  return (at < 0 ? undefined : order.slice(at + 1).find((id) => !labelled.has(id))) ?? null;
}

/** 크게 보기가 보여 주는 사진 */
export interface View {
  bin: string;
  id: string;
  /** 이 사진에 방금 이름표를 붙였고, 이어서 열 사진이 없어 머물러 있다: 그 종류 */
  stayed?: string;
}

/** 저장이 끝난 뒤의 보기: 이어서 열 사진이 있으면 그 사진, 없으면 머문다. 그사이 다른 사진으로 넘겼으면 그대로 둔다. */
export function afterGiving(
  view: View | null,
  photo: string,
  kind: string,
  next: string | null,
): View | null {
  if (view?.id !== photo) return view;
  return next === null ? { ...view, stayed: kind } : { bin: view.bin, id: next };
}

/**
 * 머문 사진에 누른 다른 숫자 키는 없는 다음 사진을 향한 것일 수 있다. 방금 붙인 이름표를 덮어쓰지 않고 거절한다.
 * 이름을 보고 누른 단추(click)는 이 사진을 향한 것이므로 받는다. 사진을 떠나거나 이름표를 되돌리면 stayed가 없어져 끝난다.
 */
export const refusedAtStay = (view: View | null, photo: string, by: 'key' | 'click' | 'stray') =>
  by === 'key' && view?.id === photo && view.stayed !== undefined;

/**
 * 머문 까닭. next: 그 뒤에 읽어 온 다음 사진이 있다. unread: 목록에 더 있지만 아직 읽지 못했다.
 * last: 목록의 마지막 사진이다. labelled: 뒤의 사진에는 이 보기에서 모두 이름표를 붙였다.
 */
export type StayReason = 'next' | 'unread' | 'last' | 'labelled';

export function stayReason(now: {
  next: string | null;
  /** 목록의 사진을 모두 읽었다 */
  complete: boolean;
  /** 읽은 사진 가운데 맨 끝이다 */
  atEnd: boolean;
}): StayReason {
  if (now.next !== null) return 'next';
  if (!now.complete) return 'unread';
  return now.atEnd ? 'last' : 'labelled';
}

/* ---------- 두 번 누른 단추 ---------- */

/** 단추를 누른 자리 */
export interface ClickPlace {
  photo: string;
  action: string;
}

/**
 * 잇단 누르기의 둘째부터는 첫 누르기가 있던 사진과 단추에만 쓴다. 저장이 빨라 그사이 다음 사진이 열렸으면 그 사진에는 쓰지 않는다.
 * clicks는 브라우저가 센 잇단 누르기의 수(event.detail)이다. 키보드로 누른 단추는 0이다.
 */
export const strayClick = (began: ClickPlace | null, at: ClickPlace, clicks: number) =>
  clicks > 1 && (began?.photo !== at.photo || began.action !== at.action);

/* ---------- 되돌리기 ---------- */

/** 이 보기에서 붙인 이름표 하나 */
export interface Given {
  /** 붙이기 전의 사진 (판과 가져온 이름표를 함께 되살린다) */
  photo: Photo;
  /** 붙이기 전의 칸 */
  from: string;
  /** 붙인 이름표의 칸 */
  to: string;
  /** 붙인 뒤의 판 */
  after: number;
}

export function given(photo: Photo, from: string, to: string): Given {
  return { photo, from, to, after: (photo.revision ?? 0) + 1 };
}

/** 마지막에 붙인 이름표를 뺀다. 같은 사진에 그 앞서 붙인 이름표는 되돌린 사진의 새 판을 가리킨다. */
export function takenBack(history: readonly Given[], done: Given, revision: number): Given[] {
  return history
    .filter((g) => g !== done)
    .map((g) =>
      g.photo.id === done.photo.id && g.after === (done.photo.revision ?? 0)
        ? { ...g, after: revision }
        : g,
    );
}

/* ---------- 저장하는 동안 누른 키 ---------- */

/** give: 지금 저장한다. keep: 앞 저장이 끝난 뒤 이 사진에 저장한다. refuse: 저장하지 않고 그렇게 말한다 */
export type PressAnswer = 'give' | 'keep' | 'refuse';

export function pressDuringSave(now: {
  /** 키를 누를 때 화면에 있던 사진 */
  photo: string;
  /** 크게 보기에서 저장하고 있는 사진 */
  saving: string | null;
  /** 이미 한 번의 키가 기다리고 있다 */
  waiting: boolean;
  /** 그 밖의 저장이나 읽기가 끝나지 않았다 */
  blocked: boolean;
  /** 저장하기 전에 사람에게 물어야 한다 */
  question: boolean;
}): PressAnswer {
  if (now.saving === null) return now.blocked || now.waiting ? 'refuse' : 'give';
  // 저장하고 있는 바로 그 사진에 누른 키는 다음 사진을 향한 것일 수 있어 어느 쪽에도 쓰지 않는다.
  return now.saving === now.photo || now.waiting || now.blocked || now.question ? 'refuse' : 'keep';
}

/* ---------- 옮기기 전의 물음 ---------- */

/** 이보다 많은 사진을 한 번에 옮기면 먼저 묻는다 */
export const ASK_ABOVE = 10;

export interface MoveQuestion {
  count: number;
  /** 이 화면에 한 번도 표시하지 않은 사진 수 */
  unseen: number;
  /** 가져온 이름표가 옮길 이름표와 다른 사진 수 */
  differing: number;
  /** 한 장을 옮길 때 그 사진의 가져온 이름표 */
  imported: string | null;
}

export const differsFromImported = (photo: Photo | undefined, label: string | undefined) =>
  photo?.importedLabel !== undefined &&
  (label === undefined || labelKey(photo.importedLabel) !== labelKey(label));

/** 옮기기 전에 물을 것이 있으면 그 수, 없으면 null */
export function moveQuestion(
  ids: readonly string[],
  photoOf: (id: string) => Photo | undefined,
  seen: ReadonlySet<string>,
  label: string | undefined,
): MoveQuestion | null {
  const differing = ids.filter((id) => differsFromImported(photoOf(id), label));
  if (ids.length <= ASK_ABOVE && !differing.length) return null;
  return {
    count: ids.length,
    unseen: ids.filter((id) => !seen.has(id)).length,
    differing: differing.length,
    imported: ids.length === 1 ? (photoOf(ids[0]!)?.importedLabel ?? null) : null,
  };
}
