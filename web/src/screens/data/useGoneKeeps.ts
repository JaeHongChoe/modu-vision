import { useEffect } from 'react';
import { ApiError, useApi, type ProjectSummary } from '../../api';
import { dropKeptProject, keptProjects } from '../../domain/boxKeep';
import { useAccount } from '../TeamSession';

/**
 * 없어진 프로젝트에 남긴 박스(boxKeep)를 이 브라우저에서 지운다. 목록은 설정을 잠시 읽지 못한 프로젝트도 빼므로, 목록에
 * 없는 프로젝트는 하나씩 물어 서버가 없다고 답할 때만 지운다.
 */
export function useGoneKeeps(projects: readonly ProjectSummary[] | undefined) {
  const api = useApi();
  const owner = useAccount()?.id;
  useEffect(() => {
    if (!projects) return;
    const listed = new Set(projects.map((p) => p.id));
    for (const id of keptProjects(owner).filter((p) => !listed.has(p)))
      api.getProject(id).catch((e: unknown) => {
        if (e instanceof ApiError && e.code === 'not_found') dropKeptProject(id, owner);
      });
  }, [api, projects, owner]);
}
