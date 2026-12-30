import { hasTrainedModel } from './domain/tasks';
import type { Project } from './api';

/**
 * 머리글이 마지막으로 읽은 프로젝트의 이름과 마친 단계.
 * 새로 고친 뒤 프로젝트를 읽지 못해도 어느 프로젝트의 어디인지 알 수 있도록 이 탭에만 남긴다.
 * 계정마다 따로 두고 다른 계정에는 보이지 않는다. 권한이나 할 일을 정하는 데는 쓰지 않는다.
 */
export interface HeaderFacts {
  name: string;
  reached: Project['reached'];
  trained: boolean;
  photoCount: Project['photoCount'];
  noTrain: boolean;
  noOperate: boolean;
}

const KEY = 'mv-project-header';

export const headerFacts = (project: Project): HeaderFacts => ({
  name: project.name,
  reached: project.reached,
  trained: hasTrainedModel(project),
  photoCount: project.photoCount,
  noTrain: !!project.access && !project.access.actions.includes('operate'),
  noOperate: project.task === 'enhancement',
});

/** 마지막으로 읽은 한 프로젝트만 둔다. */
export function keepHeader(person: string, projectId: string, facts: HeaderFacts) {
  try {
    sessionStorage.setItem(KEY, JSON.stringify({ person, projectId, facts }));
  } catch {
    /* 저장소를 못 쓰면 이 문서 안에서 읽은 값만 보인다 */
  }
}

export function keptHeader(person: string, projectId: string): HeaderFacts | undefined {
  try {
    const kept = JSON.parse(sessionStorage.getItem(KEY) ?? 'null') as {
      person?: string;
      projectId?: string;
      facts?: Partial<HeaderFacts>;
    } | null;
    if (kept?.person !== person || kept.projectId !== projectId) return undefined;
    const facts = kept.facts;
    return typeof facts?.name === 'string' && Array.isArray(facts.reached)
      ? (facts as HeaderFacts)
      : undefined;
  } catch {
    return undefined;
  }
}

/** 로그아웃하면 이 탭에 남기지 않는다. */
export function dropHeader() {
  try {
    sessionStorage.removeItem(KEY);
  } catch {
    /* 저장소를 못 쓰면 남은 것도 없다 */
  }
}

const refused = (error: unknown) =>
  ['forbidden', 'unauthorized', 'http-401', 'http-403'].includes(
    (error as { code?: string } | null)?.code ?? '',
  );

/** 머리글에 보일 값: 지금 읽은 값, 읽지 못했으면 마지막으로 읽은 값. 접근을 거절하면 앞서 읽은 이름도 보이지 않는다. */
export function headerOf(
  person: string,
  projectId: string | undefined,
  { data, error }: { data: Project | undefined; error: unknown },
): HeaderFacts | undefined {
  if (!projectId) return undefined;
  if (data?.id === projectId) return headerFacts(data);
  return error && !refused(error) ? keptHeader(person, projectId) : undefined;
}
