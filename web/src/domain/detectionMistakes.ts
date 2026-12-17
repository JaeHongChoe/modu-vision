/**
 * 검출 결과의 오판정 사진 목록: 오류 종류·불량 종류 거르기와 쪽 나눔.
 * 순서는 서버가 준 그대로 두되, 놓친 불량이 있는 사진을 먼저 보인다(놓친 불량이 가장 비싼 오류다).
 */

export type MistakeKind = 'all' | 'missed' | 'false';

export interface MistakeLike {
  missed: number;
  false: number;
  /** 놓친 박스와 잘못 그린 박스의 불량 종류 (이전 서버나 가짜 자료에는 없다) */
  classes?: readonly string[];
}

/** 오류 종류로 거른다. missed: 놓친 박스가 하나라도 있는 사진, false: 잘못 그린 박스만 있는 사진 */
export function filterMistakes<T extends MistakeLike>(
  items: readonly T[],
  kind: MistakeKind,
  cls: string | null,
): T[] {
  const kept = items.filter(
    (m) =>
      (kind === 'all' || (kind === 'missed' ? m.missed > 0 : m.missed === 0 && m.false > 0)) &&
      (!cls || (m.classes ?? []).includes(cls)),
  );
  // 놓친 불량이 있는 사진을 앞에 (같은 묶음 안의 순서는 그대로)
  return [...kept.filter((m) => m.missed > 0), ...kept.filter((m) => m.missed === 0)];
}

/** 목록에 나오는 불량 종류 (가나다순) */
export function mistakeClasses(items: readonly MistakeLike[]): string[] {
  return [...new Set(items.flatMap((m) => m.classes ?? []))].sort((a, b) => a.localeCompare(b));
}

/** 쪽 나눔. page는 0부터이며 범위를 벗어나면 마지막 쪽으로 맞춘다 */
export function pageOf(
  total: number,
  page: number,
  size: number,
): { page: number; pages: number; start: number; end: number } {
  const pages = Math.max(1, Math.ceil(total / size));
  const p = Math.min(Math.max(0, page), pages - 1);
  return { page: p, pages, start: p * size, end: Math.min(total, (p + 1) * size) };
}
