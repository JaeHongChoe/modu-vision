import { useEffect } from 'react';
import { useApi, type ProjectSummary } from '../../api';
import { keptProjects, projectFound, projectNotFound } from '../../domain/boxKeep';
import { useAccount } from '../TeamSession';

/**
 * 없어진 프로젝트에 남긴 박스(boxKeep)를 이 브라우저에서 지운다. 목록은 설정을 잠시 읽지 못한 프로젝트도 빼므로, 목록에
 * 없는 프로젝트는 하나씩 묻는다. 그 답도 지워진 프로젝트와 폴더가 잠시 보이지 않는 프로젝트를 가르지 못하므로, 일주일
 * 뒤에도 찾지 못할 때만 지운다(projectNotFound).
 */
export function useGoneKeeps(projects: readonly ProjectSummary[] | undefined) {
  const api = useApi();
  const owner = useAccount()?.id;
  useEffect(() => {
    if (!projects) return;
    const listed = new Set(projects.map((p) => p.id));
    for (const id of listed) projectFound(id, owner);
    for (const id of keptProjects(owner).filter((p) => !listed.has(p)))
      void api
        .projectFound?.(id)
        .then((found) => (found ? projectFound : projectNotFound)(id, owner))
        .catch(() => undefined); // 답을 받지 못했으면 아무것도 바꾸지 않는다
  }, [api, projects, owner]);
}
