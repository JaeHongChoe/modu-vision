import { searchText } from './searchText';
/**
 * 오늘 화면 '이어하기'에 보일 프로젝트.
 *
 * 프로젝트가 limit개 이하이면 위 확인 목록에 나온 프로젝트도 접지 않는다: 자기 프로젝트가 사라진 것처럼 보이지 않게 한다.
 * 그보다 많으면 위 목록에 없는 프로젝트부터 limit개만 보이고, 나머지는 '모두 보기'로 연다.
 */
export function resumeRows<T extends { id: string }>(
  everything: readonly T[],
  listed: ReadonlySet<string>,
  all: boolean,
  limit: number,
): readonly T[] {
  if (all || everything.length <= limit) return everything;
  return everything.filter((p) => !listed.has(p.id)).slice(0, limit);
}

/**
 * 위 확인 목록에 이름이 실제로 나온 프로젝트. 서버 요약에 재검이 있어도 확인할 권한이 없는 사람(보기 전용)의 화면에는
 * 그 목록이 없으므로, 요약만 보고 빼면 운영 중인 프로젝트가 '모두 보기' 뒤로 숨는다.
 */
export function shownAbove(
  /** 확인 목록을 서버에서 따로 읽는다 (권한이 있는 프로젝트만 온다) */
  hasQueue: boolean,
  queue: readonly { project: { id: string } }[],
  summary: readonly { project: { id: string } }[],
): ReadonlySet<string> {
  return new Set((hasQueue ? queue : summary).map((row) => row.project.id));
}

/** 오늘 화면의 어느 목록에 표시했는지와 관계없이, 읽을 수 있는 프로젝트 전체에서 찾는다. */
export function matchingProjects<T extends { name: string }>(
  everything: readonly T[],
  query: string,
): readonly T[] {
  const term = searchText(query.trim());
  return everything.filter((project) => searchText(project.name).includes(term));
}

/**
 * 이어하기의 순서: 운영 중인 프로젝트, 그다음 나머지. 각각 최근에 검사한 것부터이고, 검사가 없으면 받은 순서를 지킨다.
 * 모델 파일이 바뀌어 멈춘 프로젝트는 운영 중으로 보지 않는다.
 */
export function operatingFirst<
  T extends { activeModelId?: string | null; modelFilesChangedAt?: unknown },
>(rows: readonly T[], latestRunAt: (row: T) => string | null | undefined): T[] {
  const time = (row: T) => {
    const at = Date.parse(latestRunAt(row) ?? '');
    return Number.isFinite(at) ? at : 0;
  };
  const operating = (row: T) => Number(!!row.activeModelId && !row.modelFilesChangedAt);
  return [...rows].sort((a, b) => operating(b) - operating(a) || time(b) - time(a));
}
